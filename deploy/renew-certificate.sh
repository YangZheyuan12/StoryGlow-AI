#!/usr/bin/env sh
set -eu

docker run --rm \
  -v /etc/letsencrypt:/etc/letsencrypt \
  -v /www/wwwroot/storyglow.bond:/var/www/certbot \
  certbot/certbot renew --webroot -w /var/www/certbot --quiet

/www/server/nginx/sbin/nginx -t
/www/server/nginx/sbin/nginx -s reload
