#!/bin/bash
# Postgres 18.7 twice, one with pgvector 0.8.7 and one with 1.0.0, from their official GitHub repositories.
# usage: setup.sh WORK     needs git, gcc, make, perl, bison and flex. Does not touch any Postgres you have.
set -e; mkdir -p "$1/src"; W=$(cd "$1" && pwd); cd "$W/src"
check() { [ "$(git -C "$1" rev-parse HEAD)" = "$2" ] || { echo "$1 is not the commit this study used"; exit 1; }; }
[ -d postgres ] || git clone -q --depth 1 -b REL_18_7 https://github.com/postgres/postgres
check postgres f5c41f6681c910b3f69951bf6fb97c6d74605d25
for v in 0.8.7 1.0.0; do [ -d pgvector-$v ] || git clone -q --depth 1 -b v$v https://github.com/pgvector/pgvector pgvector-$v; done
check pgvector-0.8.7 f37c13f68b57d2c3472b2214fbcff699d6d34876
check pgvector-1.0.0 5ffa949c3f286ec8fe3b37ec4c17dd24d2522afc
(cd postgres && ./configure -q --prefix="$W/pg" --without-icu --without-readline --without-zlib && make -s -j"$(nproc)" && make -s install)
for v in 0.8.7 1.0.0; do
  rm -rf "$W/pg-$v"; cp -r "$W/pg" "$W/pg-$v"
  (cd pgvector-$v && make -s clean PG_CONFIG="$W/pg-$v/bin/pg_config" && make -s PG_CONFIG="$W/pg-$v/bin/pg_config" && make -s install PG_CONFIG="$W/pg-$v/bin/pg_config")
done
echo ready
