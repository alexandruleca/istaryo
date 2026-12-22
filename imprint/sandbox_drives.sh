# Read /proc/mounts outside and /proc/self/mountinfo in the sandbox. The
# latter distinguishes the root of a drive from a bind of a subdirectory.
windows_drives() {
	conf=/etc/wsl.conf
	[ -e "$conf" ] || conf=/dev/null
	LC_ALL=C awk -v probe="$1" '
	BEGIN { root="/mnt" }
	FILENAME == ARGV[1] {
		sub(/^[ \t]+/, "")
		if (/^\[/) automount = tolower($0) ~ /^\[automount\]/
		if (automount && tolower($0) ~ /^root[ \t]*=/) {
			sub(/^[^=]*=[ \t]*/, "")
			if (sub(/^"/, "")) sub(/".*$/, "")
			else sub(/[ \t]+[#;].*$/, "")
			sub(/[ \t\r]+$/, "")
			if (/^\//) {
				sub(/\/+$/, "")
				root=$0
			}
		}
		next
	}
	{
		if (probe) {
			if ($4 != "/") next
			for (i=7; i<=NF && $i!="-"; i++);
			if (i+2 > NF) exit 1
			source=$(i+2); target=$5; kind=$(i+1)
		} else {
			source=$1; target=$2; kind=$3
		}
		# The probe also refuses a drive-letter source on an unfamiliar filesystem.
		letter = source ~ /^[A-Za-z]:/
		if (kind !~ /^(9p|drvfs|virtiofs)$/ && !(probe && letter)) next
		# Decode the kernel escapes once, backslash last. A newline cannot
		# be represented in the list of paths the launcher consumes.
		if (target ~ /\\012/) exit 1
		gsub(/\\040/, " ", target)
		gsub(/\\011/, "\t", target)
		gsub(/\\134/, "\\", target)
		# A tag may stand for a drive. Away from the automount root only
		# the known WSL driver mount is exempt from the virtiofs rule.
		parent=target
		drive = sub(/\/[A-Za-z]$/, "", parent) && parent == root
		if (letter || drive || (kind == "virtiofs" && target != "/usr/lib/wsl/drivers")) print target
	}' "$conf" -
}
