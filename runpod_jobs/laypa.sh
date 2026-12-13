#!/bin/bash
# Step 1 on Runpod, in the image loghi/docker.laypa (user ubuntu, no SSH): enlarge the scans of every
# book in /vol/books and find the lines. Started as the pod's command; progress is in the pod log and in
# /vol/work/<book>/times.txt. A book with lines.done is skipped, so the job can be started again.
DEVICE="${DEVICE:-cuda}"
FACTOR="${FACTOR:-2}"
VOL="${VOL:-/vol}"
cd /src/laypa || exit 1
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null
one_pass() {
for book in "$VOL"/books/*/; do
  [ -d "$book" ] || continue     # an empty books folder leaves the pattern itself
  name=$(basename "$book")
  work="$VOL/work/$name"
  [ -f "$work/lines.done" ] && continue
  [ -f "$work/lines.failed" ] && continue
  mkdir -p "$work/page"
  echo "$name enlarge start $(date +%s)" >> "$work/times.txt"
  echo "=== $name enlarge $(date +%T)"
  python "$VOL/jobs/enlarge.py" "$book" "$work" "$FACTOR" || { date > "$work/lines.failed"; echo "FAILED enlarge $name"; continue; }
  echo "$name lines start $(date +%s)" >> "$work/times.txt"
  echo "=== $name lines $(date +%T)"
  if python run.py -c "$VOL/models/baseline2/config.yaml" -i "$work" -o "$work" --opts MODEL.WEIGHTS "" \
      TEST.WEIGHTS "$VOL/models/baseline2/model_best_mIoU.pth" MODEL.DEVICE "$DEVICE" > "$work/laypa.log" 2>&1; then
    echo "$name lines end $(date +%s)" >> "$work/times.txt"
    date +%T > "$work/lines.done"
    echo "=== $name lines ready $(date +%T): $(ls "$work/page" | wc -l) files in page/"
  else
    date > "$work/lines.failed"; echo "FAILED lines $name"; tail -5 "$work/laypa.log"
  fi
done
}
# WATCH=1: keep looking for new books until /vol/jobs/STOP exists (the batch loop on the pc feeds them).
if [ -n "$WATCH" ]; then
  while [ ! -f "$VOL/jobs/STOP" ]; do one_pass; sleep 15; done
else
  one_pass
fi
echo "LAYPA_ALL_DONE $(date +%T)"
date > "$VOL/work/laypa.all.done"
[ -n "$NOSLEEP" ] || sleep infinity
