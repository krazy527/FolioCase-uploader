FROM python:3.11-slim-trixie

ARG COMFY_REF=f2bb3230b796f6a486894fc3b597db2c0b9538c9
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates ffmpeg git libgl1 libglib2.0-0t64 build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN git init /opt/ComfyUI \
    && git -C /opt/ComfyUI fetch --depth 1 https://github.com/Comfy-Org/ComfyUI.git "$COMFY_REF" \
    && git -C /opt/ComfyUI checkout --detach FETCH_HEAD \
    && test "$(git -C /opt/ComfyUI rev-parse HEAD)" = "$COMFY_REF"

COPY torch-constraints.txt nodes.lock /opt/takelab-build/
RUN python -m pip install --index-url https://download.pytorch.org/whl/cu128 -r /opt/takelab-build/torch-constraints.txt \
    && python -m pip install -c /opt/takelab-build/torch-constraints.txt -r /opt/ComfyUI/requirements.txt

RUN set -eu; \
    while read -r repo commit extra; do \
      case "$repo" in ''|\#*) continue ;; esac; \
      printf '%s\n' "$repo" | grep -Eq '^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git$'; \
      printf '%s\n' "$commit" | grep -Eq '^[a-f0-9]{40}$'; \
      test -z "$extra"; \
      node="/opt/ComfyUI/custom_nodes/$(basename "$repo" .git)"; \
      test ! -e "$node"; \
      git init "$node"; \
      git -C "$node" fetch --depth 1 "$repo" "$commit"; \
      git -C "$node" checkout --detach FETCH_HEAD; \
      test "$(git -C "$node" rev-parse HEAD)" = "$commit"; \
      if test -f "$node/requirements.txt"; then \
        python -m pip install -c /opt/takelab-build/torch-constraints.txt -r "$node/requirements.txt"; \
      fi; \
    done < /opt/takelab-build/nodes.lock; \
    python -m pip check

WORKDIR /opt/ComfyUI
RUN python -c 'import torch; assert torch.version.cuda and torch.version.cuda.startswith("12.8")' \
    && ffmpeg -version && ffprobe -version && python main.py --help > /dev/null
