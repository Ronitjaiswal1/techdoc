#!/usr/bin/env bash
# CPU smoke test of the Kaggle training script on a tiny subset (GPU hidden, demo servers untouched).
set -e
export PATH=$HOME/.local/bin:$PATH
REPO=/mnt/d/technical-document-ai/technical_mvp
IN=~/ft-input
mkdir -p $IN/data $IN/model
cp -u ~/ft-data/enhi/* $IN/data/
(cd $REPO/src && rm -f $IN/data/techdoc_pkg.zip && ~/techdoc-venvs/ftdata/bin/python -c "
import zipfile, pathlib
z = zipfile.ZipFile('$IN/data/techdoc_pkg.zip', 'w', zipfile.ZIP_DEFLATED)
for p in pathlib.Path('techdoc').rglob('*'):
    if p.is_file() and '__pycache__' not in p.parts: z.write(p)
z.close()")
[ -f $IN/model/model.safetensors ] || cp $REPO/data/indictrans2-en-indic-dist-200m/* $IN/model/
[ -d ~/ft-pylib/sacrebleu ] || uv pip install -q --target ~/ft-pylib "sacrebleu==2.5.1" portalocker tabulate colorama lxml --no-deps
cd ~
CUDA_VISIBLE_DEVICES="" FT_DRYRUN=1 FT_INPUT=$IN FT_WORK=~/ft-dry/ft PYTHONPATH=~/ft-pylib \
  ~/techdoc-venvs/translator/bin/python $REPO/finetune/kaggle/train_indictrans2_shiksha.py 2>&1 | grep -v -E "Warning|warn\(" | tail -60
ls -la ~/ft-dry/ft ~/ft-dry/ft/model | head -40
