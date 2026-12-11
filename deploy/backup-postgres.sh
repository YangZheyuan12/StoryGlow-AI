#!/usr/bin/env sh
set -eu

backup_dir=/opt/storyglow/backups
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$backup_dir/storyglow-$timestamp.dump"
temporary="$target.partial"

umask 077
mkdir -p "$backup_dir"

docker exec storyglow-postgres-1 \
  pg_dump -U storyglow -d storyglow -Fc > "$temporary"

test -s "$temporary"
mv "$temporary" "$target"

# The directory is fixed above; only expired StoryGlow dump files are removed.
find "$backup_dir" -maxdepth 1 -type f -name 'storyglow-*.dump' -mtime +14 -delete

printf '%s\n' "$target"
