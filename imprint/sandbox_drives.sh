# Read /proc/mounts outside and /proc/self/mountinfo in the sandbox. The
# latter distinguishes the root of a drive from a bind of a subdirectory.
windows_drives() {
	LC_ALL=C awk -v probe="$1" '
	{
		if (probe) {
			for (i=7; i<=NF && $i!="-"; i++);
			if (i+2 > NF) exit 1
			source=$(i+2); target=$5; kind=$(i+1)
			# WSL binds each virtiofs drive from a folder of one share, named by a GUID (ADR 0690).
			share = kind == "virtiofs" && length($4) == 37 && $4 ~ /^\/[0-9A-Fa-f-]+$/
			if ($4 != "/" && !share) next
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
		# WSL mounts these for itself. Any other source may be a drive or a
		# Windows network share, whatever its tag and place.
		own = source " " target
		if (own == "drivers /usr/lib/wsl/drivers" || own == "lib /usr/lib/wsl/lib" || own == "tools /init") next
		print target
	}' -
}
