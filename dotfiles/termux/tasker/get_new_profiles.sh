#!/data/data/com.termux/files/usr/bin/bash

file1="$1"
file2="$2"
output="$3"

# Validate input
if [[ ! -f "$file1" || ! -f "$file2" ]]; then
  echo "Usage: $0 file1.txt file2.txt output.txt"
  exit 1
fi

# Normalize line endings and remove carriage returns (important if files come from Windows)
awk '{ sub(/\r$/, ""); lines[$0]; next } END { for (line in lines) print line }' "$file1" > $TMPDIR/clean1.txt
awk '{ sub(/\r$/, ""); print }' "$file2" > $TMPDIR/clean2.txt

# Compare using awk
awk 'NR==FNR {a[$0]; next} !($0 in a)' $TMPDIR/clean1.txt $TMPDIR/clean2.txt > "$output"
