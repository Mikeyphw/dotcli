#!/bin/bash

# Run bleachbit with sudo, suppress output, save summary to temp file
sudo bleachbit -c --preset > /tmp/bleachbit_sudo.log 2>&1

# Run bleachbit without sudo, suppress output, save summary to temp file
bleachbit -c --preset > /tmp/bleachbit_user.log 2>&1

# Function to extract disk space and files deleted from log
extract_summary() {
  local file="$1"
  local disk_space=$(grep -oP 'Disk space recovered: \K[\d\.]+[A-Za-z]+' "$file" | head -1)
  local files_deleted=$(grep -oP 'Files deleted: \K\d+' "$file" | head -1)
  echo "$disk_space $files_deleted"
}

# Convert disk space string to kilobytes for summation
to_kb() {
  local size_str="$1"
  local num=$(echo "$size_str" | grep -oP '^[\d\.]+')
  local unit=$(echo "$size_str" | grep -oP '[A-Za-z]+$' | tr '[:upper:]' '[:lower:]')

  case "$unit" in
    b) echo "$num / 1024" | bc -l ;;       # bytes to KB
    kb) echo "$num" ;;                     # KB
    mb) echo "$num * 1024" | bc -l ;;     # MB to KB
    gb) echo "$num * 1024 * 1024" | bc -l ;; # GB to KB
    *) echo "0" ;;                        # unknown unit
  esac
}

# Extract summaries
read sudo_disk sudo_files < <(extract_summary /tmp/bleachbit_sudo.log)
read user_disk user_files < <(extract_summary /tmp/bleachbit_user.log)

# Convert disk space to KB
sudo_disk_kb=$(to_kb "$sudo_disk")
user_disk_kb=$(to_kb "$user_disk")

# Sum disk space and files deleted
total_disk_kb=$(echo "$sudo_disk_kb + $user_disk_kb" | bc)
total_files=$((sudo_files + user_files))

# Convert total disk space back to MB for display
total_disk_mb=$(echo "scale=2; $total_disk_kb / 1024" | bc)

# Print combined summary
echo "Total disk space recovered: ${total_disk_mb}MB"
echo "Total files deleted: $total_files"

# Clean up temp files
rm -f /tmp/bleachbit_sudo.log /tmp/bleachbit_user.log
