#!/bin/bash
# Runs inside the benchmark image as its normal user. Checks that every language runs something and every database starts.
set -euo pipefail
cd "$(mktemp -d)"
code=0; timeout 10 su root -c true || code=$?; [ "$code" = 1 ] && echo "su does not wait for a password"
claude --version; node --version; npm --version; pnpm --version; yarn --version; uv --version
python3 -m venv v && v/bin/pip -q install flask && echo "python ok"
printf 'package main\nfunc main(){println("go ok")}\n' > m.go && go run m.go
printf 'fn main(){println!("rust ok");}\n' > m.rs && rustc m.rs && ./m && cargo --version
gem install -q --no-document sqlite3 pg mysql2 && ruby -e 'require "openssl"; require "pg"; puts "ruby #{RUBY_VERSION} ok"' && bundle --version
php -r 'new PDO("sqlite::memory:"); extension_loaded("pdo_mysql") && extension_loaded("pdo_pgsql") || exit(1); echo "php ok\n";'
composer --version
java -version; mvn -q -v
dotnet new console -o net > /dev/null && dotnet run --project net
initdb -D pg > /dev/null && pg_ctl -D pg -o "-p 5599" -l pg.log -w start > /dev/null
psql -p 5599 -d postgres -c 'select 1' > /dev/null
pg_ctl -D pg stop > /dev/null
echo "postgres ok"
mariadb-install-db --auth-root-authentication-method=normal --datadir="$PWD/my" > /dev/null
mariadbd --datadir="$PWD/my" --socket="$PWD/my.sock" --port=3399 > my.log 2>&1 &
for _ in $(seq 30); do mariadb-admin --socket="$PWD/my.sock" ping > /dev/null 2>&1 && break; sleep 1; done
mariadb -u root --socket="$PWD/my.sock" -e 'create database x' && mariadb-admin -u root --socket="$PWD/my.sock" shutdown
echo "mariadb ok"
redis-server --port 6399 --daemonize yes > /dev/null && sleep 1
redis-cli -p 6399 ping
redis-cli -p 6399 shutdown nosave
