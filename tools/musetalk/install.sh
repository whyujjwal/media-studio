#!/usr/bin/env bash
# Install MuseTalk 1.5 into the toolkit (run from the toolkit root): code pinned under
# tools/musetalk/src (not committed), env envs/musetalk (Python 3.10), weights under
# models/musetalk at pinned revisions, checked against tools/musetalk/models.sha256.
# About 6.2 GB in all (env 1.6 GB, weights 4.6 GB). Licence evidence: docs/licenses/musetalk.txt.
set -euo pipefail
MS=bin/ms
CODE_SHA=2536eaf06b85f775d8e04b7fd81bf6699155a58d
D=models/musetalk
PY=envs/musetalk/bin/python
HF=envs/musetalk/bin/huggingface-cli

[ -d tools/musetalk/src/.git ] || $MS run git clone -q https://github.com/TMElyralab/MuseTalk tools/musetalk/src
git -C tools/musetalk/src checkout -q "$CODE_SHA"
ln -sfn ../../../models/musetalk tools/musetalk/src/models

$MS run uv python install 3.10
[ -x "$PY" ] || $MS run uv venv --python 3.10 envs/musetalk
$MS run uv pip install --python "$PY" torch==2.5.1 torchvision==0.20.1 torchaudio==2.5.1 diffusers==0.30.2 accelerate==0.28.0 \
  numpy==1.23.5 opencv-python==4.9.0.80 soundfile==0.12.1 transformers==4.39.2 huggingface_hub==0.30.2 librosa==0.11.0 \
  einops==0.8.1 omegaconf ffmpeg-python "imageio[ffmpeg]" "moviepy<2" scipy tqdm mmengine==0.10.7 "setuptools<70" cython \
  ninja json_tricks munkres terminaltables pycocotools shapely addict yapf termcolor rich matplotlib
# mmcv with its compiled ops (RTMPose's CSPNeXt backbone pulls mmdet, which imports mmcv.ops).
# mmcv 2.0.1 needs three source patches to build against torch 2.5 with current Apple clang:
# C++17 instead of C++14, -Wno-invalid-specialization (torch headers specialise std::is_arithmetic),
# and no MPS ops (they reference an MPSStream API torch 2.5 no longer has). CPU ops only; several minutes.
B=cache/build/mmcv-2.0.1
if [ ! -d "$B" ]; then
  mkdir -p cache/build
  $MS run curl -fsSL -o cache/build/mmcv-2.0.1.tar.gz https://files.pythonhosted.org/packages/ab/03/6c4fb70f2c547ab96cbf66a235aa4465631f77d045e57d84d941b3e66311/mmcv-2.0.1.tar.gz
  tar -xzf cache/build/mmcv-2.0.1.tar.gz -C cache/build
  "$PY" - "$B/setup.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace("-std=c++14", "-std=c++17").replace("'-std=c++17']", "'-std=c++17', '-Wno-invalid-specialization']")
s = s.replace("""        elif (hasattr(torch.backends, 'mps')
              and torch.backends.mps.is_available()) or os.getenv(
                  'FORCE_MPS', '0') == '1':""", "        elif os.getenv('FORCE_MPS', '0') == '1':")
open(p, "w").write(s)
PYEOF
fi
MMCV_WITH_OPS=1 MAX_JOBS=8 $MS run uv pip install --python "$PY" --no-build-isolation "$B"
$MS run uv pip install --python "$PY" --no-deps mmdet==3.1.0 mmpose==1.1.0
$MS run uv pip install --python "$PY" --no-build-isolation xtcocotools==1.14.3

mkdir -p "$D/face-parse-bisent"
$MS run "$HF" download TMElyralab/MuseTalk --revision c9ac4cdcedcae22c186fbbf67261961e246c4760 --local-dir "$D" --include musetalkV15/musetalk.json musetalkV15/unet.pth
$MS run "$HF" download stabilityai/sd-vae-ft-mse --revision 31f26fdeee1355a5c34592e401dd41e45d25a493 --local-dir "$D/sd-vae" --include config.json diffusion_pytorch_model.safetensors
$MS run "$HF" download openai/whisper-tiny --revision 169d4a4341b33bc18d8881c4b69c2e104e1cc0af --local-dir "$D/whisper" --include config.json model.safetensors preprocessor_config.json
if [ ! -f "$D/dwpose/dw-ll_ucoco_384.pth" ]; then
  $MS run "$HF" download yzd-v/DWPose --revision 1a7144101628d69ee7a3768d1ee3a094070dc388 --local-dir "$D/dwpose" --include dw-ll_ucoco_384.pth
  mv "$D/dwpose/dw-ll_ucoco_384.pth" "$D/dwpose/dw-ll_ucoco_384.orig.pth"
  $MS run "$PY" tools/musetalk/clean_dwpose.py "$D/dwpose/dw-ll_ucoco_384.orig.pth" "$D/dwpose/dw-ll_ucoco_384.pth"
fi
[ -f "$D/face-parse-bisent/resnet18-5c106cde.pth" ] || $MS run curl -fL -o "$D/face-parse-bisent/resnet18-5c106cde.pth" https://download.pytorch.org/models/resnet18-5c106cde.pth
[ -f "$D/face-parse-bisent/79999_iter.pth" ] || $MS run uvx gdown 154JgKpzCPW82qINcVieuPH3fZ2e0P812 -O "$D/face-parse-bisent/79999_iter.pth"
# S3FD face detector used by MuseTalk's vendored face_detection (face-alignment project, BSD-3-Clause).
mkdir -p models/torch/hub/checkpoints
[ -f models/torch/hub/checkpoints/s3fd-619a316812.pth ] || $MS run curl -fL -o models/torch/hub/checkpoints/s3fd-619a316812.pth https://www.adrianbulat.com/downloads/python-fan/s3fd-619a316812.pth
echo "619a31681264d3f7f7fc7a16a42cbbe8b23f31a256f75a366e5a1bcd59b33543  models/torch/hub/checkpoints/s3fd-619a316812.pth" | shasum -a 256 -c
(cd "$D" && shasum -a 256 -c ../../tools/musetalk/models.sha256)
