#!/usr/bin/env bash
# Campagne complète de non-régression (audit 1.6). Rapports JUnit écrits dans tests/reports (lus par le rapport d'audit).
#   ARCHIPEL_TEST_DATABASE_URL=postgresql+psycopg://… bash tests/non_regression.sh
set -u
cd "$(dirname "$0")"
PY=../.venv/bin/python
R=reports
mkdir -p "$R"
rc=0
echo "== serveur – SQLite";      env -u ARCHIPEL_TEST_DATABASE_URL $PY -m pytest backend --junitxml=$R/pytest_sqlite.xml >$R/.sqlite.log 2>&1 || rc=1
echo "== serveur – PostgreSQL";  $PY -m pytest backend --junitxml=$R/pytest_postgres.xml >$R/.pg.log 2>&1 || rc=1
echo "== synchro – SQLite";      env -u ARCHIPEL_TEST_DATABASE_URL $PY -m pytest sync --junitxml=$R/sync_sqlite.xml >$R/.sync_sqlite.log 2>&1 || rc=1
echo "== synchro – PostgreSQL";  $PY -m pytest sync --junitxml=$R/sync_postgres.xml >$R/.sync_pg.log 2>&1 || rc=1
for f in pytest_sqlite pytest_postgres sync_sqlite sync_postgres; do
  $PY -c "import xml.etree.ElementTree as E,sys; r=E.parse('$R/$f.xml').getroot(); s=r if r.tag=='testsuite' else r[0]; t,fa,e,sk=(int(s.get(k,0)) for k in ('tests','failures','errors','skipped')); print('$f', f'{t-fa-e-sk}/{t} réussis, {fa+e} échec(s), {sk} ignoré(s)')"
done
exit $rc
