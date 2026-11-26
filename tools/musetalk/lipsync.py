"""ms lipsync: re-voice a talking-head clip with new audio using MuseTalk 1.5, on Apple silicon.

    ms lipsync --video base.mp4 --audio line.wav --out result.mp4 [--fp16] [--batch 8] [--cpu]

The base clip should show one face, frontal, mouth visible, ideally 25 fps. If the audio
is longer than the clip, the clip plays forwards then backwards (ping-pong) to cover it,
so a calm 10-20 s base clip can carry any length of speech.

Face tracking of a base clip (the slow part) is cached in cache/musetalk/<sha>.json,
so re-voicing the same clip again starts straight at generation.

Upstream code lives in tools/musetalk/src (pinned clone); this wrapper only changes
where things run (MPS instead of CUDA), moves every batch to the device, quotes paths
and caches face tracking. Weights are read from models/musetalk (no downloads at run time).
"""
import os

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # ops MPS lacks fall back to CPU

import argparse
import copy
import glob
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
MS_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODELS = os.path.join(MS_ROOT, "models", "musetalk")
CACHE = os.path.join(MS_ROOT, "cache", "musetalk")


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                return h.hexdigest()
            h.update(b)


def run(cmd):
    subprocess.run(cmd, check=True)


def main():
    p = argparse.ArgumentParser(prog="ms lipsync", description="Re-voice a talking-head clip with new audio (MuseTalk 1.5).")
    p.add_argument("--video", required=True, help="base clip (or a single image) with one visible face")
    p.add_argument("--audio", required=True, help="speech to lip-sync to (any format ffmpeg reads)")
    p.add_argument("--out", required=True, help="output .mp4")
    p.add_argument("--fp16", action="store_true", help="half precision: faster, slightly softer")
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--cpu", action="store_true", help="force CPU (slow)")
    p.add_argument("--fps", type=int, default=25, help="working frame rate (the model was trained at 25)")
    p.add_argument("--extra-margin", type=int, default=10, help="extra pixels below the chin")
    p.add_argument("--parsing-mode", default="jaw", choices=["jaw", "raw"])
    p.add_argument("--cheek-width", type=int, default=90)
    args = p.parse_args()

    video = os.path.abspath(args.video)
    audio = os.path.abspath(args.audio)
    out = os.path.abspath(args.out)
    for f in (video, audio):
        if not os.path.isfile(f):
            sys.exit(f"ms lipsync: not found: {f}")
    if not os.path.isdir(os.path.join(MODELS, "musetalkV15")):
        sys.exit("ms lipsync: MuseTalk weights missing (models/musetalk); run the install steps in manifest.json (id musetalk)")

    # Upstream code opens ./models/... relative to its own folder.
    os.chdir(SRC)
    sys.path[:0] = [SRC, os.path.join(SRC, "musetalk", "utils")]

    import cv2
    import numpy as np
    import torch
    from transformers import WhisperModel

    # Every checkpoint this tool reads was verified to load weights-only (see
    # docs/licenses/musetalk.txt), so refuse anything that would need pickle code.
    _load = torch.load
    def _safe_load(*a, **k):
        k["weights_only"] = True
        return _load(*a, **k)
    torch.load = _safe_load

    device = torch.device("mps" if (torch.backends.mps.is_available() and not args.cpu) else "cpu")
    t0 = time.time()
    print(f"device: {device}", flush=True)

    from musetalk.utils.utils import load_all_model
    from musetalk.utils.audio_processor import AudioProcessor
    from musetalk.utils.face_parsing import FaceParsing
    from musetalk.utils.blending import get_image
    from musetalk.utils.preprocessing import get_landmark_and_bbox, read_imgs, coord_placeholder

    vae, unet, pe = load_all_model(device=device)
    dtype = torch.float16 if args.fp16 else torch.float32
    pe = pe.to(device=device, dtype=dtype)
    vae.vae = vae.vae.to(device=device, dtype=dtype)
    vae.device = device
    vae._use_float16 = args.fp16
    unet.model = unet.model.to(device=device, dtype=dtype)
    timesteps = torch.tensor([0], device=device)

    whisper_dir = os.path.join("models", "whisper")
    audio_processor = AudioProcessor(feature_extractor_path=whisper_dir)
    whisper = WhisperModel.from_pretrained(whisper_dir).to(device=device, dtype=dtype).eval()
    whisper.requires_grad_(False)
    fp = FaceParsing(left_cheek_width=args.cheek_width, right_cheek_width=args.cheek_width)
    print(f"models loaded in {time.time() - t0:.0f}s", flush=True)

    work = tempfile.mkdtemp(prefix="ms-lipsync.")
    try:
        frames_dir = os.path.join(work, "frames")
        os.makedirs(frames_dir)
        is_image = os.path.splitext(video)[1].lower() in (".png", ".jpg", ".jpeg", ".webp")
        if is_image:
            shutil.copy(video, os.path.join(frames_dir, "00000000.png"))
        else:
            run(["ffmpeg", "-v", "error", "-i", video, "-vf", f"fps={args.fps}", "-start_number", "0", os.path.join(frames_dir, "%08d.png")])
        img_list = sorted(glob.glob(os.path.join(frames_dir, "*.png")))
        if not img_list:
            sys.exit("ms lipsync: no frames decoded from the video")

        # Face tracking, cached per base clip.
        os.makedirs(CACHE, exist_ok=True)
        key = f"{sha256(video)}-{args.fps}"
        coord_file = os.path.join(CACHE, f"{key}.json")
        if os.path.exists(coord_file):
            with open(coord_file) as f:
                coord_list = [tuple(c) for c in json.load(f)]
            frame_list = read_imgs(img_list)
            print(f"face tracking: cached ({len(coord_list)} frames)", flush=True)
        else:
            t = time.time()
            coord_list, frame_list = get_landmark_and_bbox(img_list, 0)
            coord_list = [tuple(int(v) for v in c) for c in coord_list]
            with open(coord_file, "w") as f:
                json.dump(coord_list, f)
            print(f"face tracking: {len(coord_list)} frames in {time.time() - t:.0f}s", flush=True)
        if all(c == coord_placeholder for c in coord_list):
            sys.exit("ms lipsync: no face found in the base clip")

        # Audio features -> one chunk per output frame.
        feats, librosa_len = audio_processor.get_audio_feature(audio)
        chunks = audio_processor.get_whisper_chunk(feats, device, dtype, whisper, librosa_len, fps=args.fps,
                                                   audio_padding_length_left=2, audio_padding_length_right=2)

        # Encode the face crop of every base frame once.
        latents = []
        for bbox, frame in zip(coord_list, frame_list):
            if bbox == coord_placeholder:
                continue
            x1, y1, x2, y2 = bbox
            y2 = min(y2 + args.extra_margin, frame.shape[0])
            crop = cv2.resize(frame[y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
            latents.append(vae.get_latents_for_unet(crop))
        frame_cycle = frame_list + frame_list[::-1]
        coord_cycle = coord_list + coord_list[::-1]
        latent_cycle = latents + latents[::-1]

        # Generate mouths batch by batch.
        t = time.time()
        n = len(chunks)
        res = []
        with torch.no_grad():
            for s in range(0, n, args.batch):
                idx = range(s, min(n, s + args.batch))
                w = torch.stack([chunks[i] for i in idx]).to(device=device, dtype=dtype)
                l = torch.cat([latent_cycle[i % len(latent_cycle)] for i in idx], dim=0).to(device=device, dtype=dtype)
                pred = unet.model(l, timesteps, encoder_hidden_states=pe(w)).sample
                res.extend(vae.decode_latents(pred))
                print(f"\rgenerating {min(n, s + args.batch)}/{n} frames", end="", flush=True)
        print(f"\ngenerated {n} frames in {time.time() - t:.0f}s ({n / max(1e-6, time.time() - t):.1f} fps)", flush=True)

        # Paste mouths back into the full frames.
        out_dir = os.path.join(work, "out")
        os.makedirs(out_dir)
        for i, face in enumerate(res):
            bbox = coord_cycle[i % len(coord_cycle)]
            ori = copy.deepcopy(frame_cycle[i % len(frame_cycle)])
            if bbox == coord_placeholder:
                cv2.imwrite(os.path.join(out_dir, f"{i:08d}.png"), ori)
                continue
            x1, y1, x2, y2 = bbox
            y2 = min(y2 + args.extra_margin, ori.shape[0])
            face = cv2.resize(face.astype(np.uint8), (x2 - x1, y2 - y1))
            cv2.imwrite(os.path.join(out_dir, f"{i:08d}.png"), get_image(ori, face, [x1, y1, x2, y2], mode=args.parsing_mode, fp=fp))

        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        run(["ffmpeg", "-y", "-v", "error", "-r", str(args.fps), "-i", os.path.join(out_dir, "%08d.png"), "-i", audio,
             "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", out])
        print(f"wrote {out} ({n / args.fps:.1f}s) in {time.time() - t0:.0f}s total", flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
