#!/data/data/com.termux/files/usr/bin/env bash

# Color definitions
magenta="\033[1;35m"
green="\033[1;32m"
white="\033[1;37m"
blue="\033[1;34m"
red="\033[1;31m"
black="\033[1;40;30m"
yellow="\033[1;33m"
cyan="\033[1;36m"
reset="\033[0m"
c0=${reset}
c1=${magenta}
c2=${green}
c3=${white}
c4=${blue}
c5=${red}
c6=${yellow}
c7=${cyan}
c8=${black}

# System info functions
function getCodeName() {
  codename="$(getprop ro.product.board)"
}

function getClientBase() {
  client_base="$(getprop ro.com.google.clientidbase)"
}

function getModel() {
  model="$(getprop ro.product.brand) $(getprop ro.product.model)"
}

function getDistro() {
  os="$(uname -o) $(uname -m)"
}

function getKernel() {
  kernel="$(uname -r)"
}

function getTotalPackages() {
  package_manager="$(which {apt,dpkg} 2>/dev/null | grep -v "not found" | awk -F/ 'NR==1{print $NF}')"
  case "${package_manager}" in
    "apt" )
      packages=$(apt list --installed 2>/dev/null | wc -l)
    ;;
    "dpkg" )
      packages=$(dpkg-query -l | wc -l)
    ;;
    "" )
      packages="Unknown"
    ;;
  esac
}

function getShell() {
  shell="$(basename $SHELL)"
}

function getUptime() {
  uptime="$(uptime --pretty | sed 's/up//')"
}

function getMemoryUsage() {
  _MEM="Mem:"
  _GREP_ONE_ROW="$(free --mega | grep "${_MEM}")"
  _TOTAL="$(echo ${_GREP_ONE_ROW} | awk '{print $2}')"
  _USED="$(echo ${_GREP_ONE_ROW} | awk '{print $3}')"
  memory="${_USED}MB / ${_TOTAL}MB"
}

function getDiskUsage() {
  _MOUNTED_ON="/data"
  _GREP_ONE_ROW="$(df -h | grep ${_MOUNTED_ON})"
  _SIZE="$(echo ${_GREP_ONE_ROW} | awk '{print $2}')"
  _USED="$(echo ${_GREP_ONE_ROW} | awk '{print $3}')"
  _AVAIL="$(echo ${_GREP_ONE_ROW} | awk '{print $4}')"
  _USE="$(echo ${_GREP_ONE_ROW} | awk '{print $5}' | sed 's/%//')"
  storage="${_USED}B / ${_SIZE}B = ${_AVAIL}B (${_USE}%)"
}

function main() {
#  getCodeName
  getClientBase
  getModel
  getDistro
  #getKernel
  getTotalPackages
  getShell
  getUptime
  getMemoryUsage
  getDiskUsage
}

main
# System info panel
echo -e "${c5}┌────────────────────────────────────────────┐"
echo -e "${c5}│${c0} ${c6}HOST${c0}     ${model}"
#echo -e "${c5}│${c0} ${c2}CODE${c0}     ${codename}${c5}@${c0}${client_base}"
echo -e "${c5}│${c0} ${c4}OS${c0}       ${os}"
#echo -e "${c5}│${c0} ${c7}KERNEL${c0}   ${kernel}"
echo -e "${c5}│${c0} ${c1}PACKAGES${c0} ${packages}"
echo -e "${c5}│${c0} ${c5}SHELL${c0}    ${shell}"
echo -e "${c5}│${c0} ${c6}UPTIME${c0}   ${uptime}"
echo -e "${c5}│${c0} ${c1}MEMORY${c0}   ${memory}"
echo -e "${c5}│${c0} ${c2}DISK${c0}     ${storage}"
echo -e "${c5}└────────────────────────────────────────────┘"

# Define color
art_color="${c6}"
text_color="${c3}"
quote_color="${c4}"
label_color="${c5}"

# Define art and text arrays
art_lines=(
"⠀⡤⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀"
"⠈⢇⠈⠓⡀⠀⠀⠀⢀⣀⠤⠔⠖⠒⠛⠉⠐⠒⠠⠄⣀⠀⠀⠀⠀⠀⠀⠀"
"⠀⠀⢣⢀⠱⠀⠀⣞⠍⠀⣠⡶⣶⣶⢲⣶⣤⣤⣠⢀⠈⠛⢦⢀⠀⠀⠀⠀"
"⠀⠀⠀⢳⣿⣇⠀⠱⡀⢰⣿⣧⣹⣿⣿⣿⣿⣽⡿⣷⣵⡄⠀⢯⠁⡀⠀⠀"
"⡀⠀⠀⠈⣏⣹⢆⠀⠈⠛⠛⢛⢉⡔⢺⣿⣿⣟⣿⣿⣿⣏⠀⢨⣧⣿⡄⠀"
"⣼⢫⡶⡶⣾⣡⣫⣦⡀⡠⢺⣿⢿⣴⢟⣻⣿⣿⣿⣿⣿⣿⣦⣌⢻⢸⣿⡀"
"⠈⠑⠛⠻⠾⣿⣥⠉⢯⡛⡞⢳⣦⣿⣻⣿⣷⣿⣿⣿⣿⠿⣿⣞⡄⣸⣿⡇"
"⡄⠀⠀⠀⠀⢈⢿⣿⣧⣴⣥⣼⣻⠿⣿⢇⣽⣸⡿⣿⠿⢜⣿⣿⣿⣿⣿⠀"
"⣰⣧⡀⠀⣀⣿⣏⣵⢶⣮⠗⡑⣡⣮⣿⣿⣿⣿⣷⠋⠀⠀⠈⠙⣿⡿⠁⠀"
"⣿⡝⠝⢶⡿⣾⢭⡿⠛⢡⠏⣼⣿⣿⢿⣿⢿⠗⠃⠀⠀⠀⠀⠀⢀⠁⠀⠀"
"⣾⣿⣶⣾⣧⣿⣧⠞⠂⠁⠀⢮⡿⠛⠛⠊⠁⠀⠀⠀⠀⠀⠀⠀⡆⠀⠀⠀"
"⠈⠻⡟⠧⣉⠿⠷⠷⠢⣐⡀⠸⢁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡂⠀⠀⠀"
"⠀⢸⢰⡆⢠⠒⣊⣉⣑⠾⡊⢂⠡⢧⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡂⠀⠀⠀"
"⠀⠘⠀⣴⠄⠚⠙⠋⠉⠁⠈⠨⣇⠢⠣⡀⠀⠀⠀⠀⠀⠀⠀⠀⠂⠀⠀⠀"
"⠀⠀⠛⠈⠓⡀⠀⠀⠀⠀⠀⠀⠈⠑⢔⠑⠤⣀⠀⠀⠀⠀⠀⠀⠁⠀⠀⠀"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠢⢀⣈⠂⠤⠤⠤⠤⢤⣤⣀⠀"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠙⠒⠧⣐⠂⠁⠈⠛⠷"
"⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⠀⠀⠀⠀⠀"
)

text_lines=(
)

# Print side-by-side
for i in "${!art_lines[@]}"; do
  line="${art_lines[$i]}"
  if [ $i -lt ${#text_lines[@]} ]; then
    echo -e "${art_color}${line}   ${text_lines[$i]}"
  else
    echo -e "${art_color}${line}"
  fi
done
# Text below the art
echo -e "${c5}   [XENOMORPH DETECTED]"
echo -e "${c3}   STAY FROSTY, MARINE."
echo -e "${c4}   \"In space, no one can hear you scream.\""
