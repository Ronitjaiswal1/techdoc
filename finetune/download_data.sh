#!/usr/bin/env bash
# Download Shiksha (CC BY 4.0) train shards + FLORES-200 (CC BY-SA 4.0) into ~/ft-data.
set -e
D=~/ft-data; mkdir -p $D; cd $D
B=https://huggingface.co/datasets/SPRINGLab/shiksha/resolve/main/data
for i in 0 1 2 3; do
  f=shiksha_train_$i.parquet
  [ -s $f ] || curl -sL --retry 5 -o $f "$B/train-0000$i-of-00004.parquet"
done
[ -s flores200_dataset.tar.gz ] || curl -sL --retry 5 -o flores200_dataset.tar.gz https://dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz
[ -d flores200_dataset ] || tar xzf flores200_dataset.tar.gz
ls -la $D; wc -l flores200_dataset/devtest/eng_Latn.devtest flores200_dataset/devtest/hin_Deva.devtest flores200_dataset/dev/hin_Deva.dev
~/techdoc-venvs/ftdata/bin/python /mnt/d/technical-document-ai/technical_mvp/finetune/explore_shiksha.py
