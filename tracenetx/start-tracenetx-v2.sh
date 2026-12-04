#!/usr/bin/env bash
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$ROOT/.env" ] && set -a && . "$ROOT/.env" && set +a
: "${NEO4J_PASSWORD:?Set NEO4J_PASSWORD (copy .env.example to .env)}"
# TraceNetX one-command launcher: Neo4j -> backend -> frontend -> open browser

# 1. Neo4j: start existing container or create it
if ! docker ps -a --format '{{.Names}}' | grep -qx neo4j; then
  echo "[0] Creating Neo4j container..."
  docker run -d --name neo4j --restart unless-stopped \
    -p 7474:7474 -p 7687:7687 \
    -e NEO4J_AUTH=neo4j/${NEO4J_PASSWORD} \
    -v neo4j_data:/data neo4j:5 >/dev/null
else
  docker start neo4j >/dev/null 2>&1
fi

# 2. Wait until Neo4j really answers queries (not just the port)
echo "[0] Waiting for Neo4j to be ready..."
for i in $(seq 1 60); do
  docker exec neo4j cypher-shell -u neo4j -p "$NEO4J_PASSWORD" "RETURN 1" >/dev/null 2>&1 \
    && { echo "    Neo4j ready"; break; }
  sleep 2
done

# 3. Run the original script (backend + frontend)
bash ~/start-tracenetx-v2.core.sh

# 4. Wait for backend health and UI
echo "[*] Waiting for backend + UI..."
for i in $(seq 1 60); do
  curl -sf http://localhost:8101/health >/dev/null 2>&1 \
    && curl -sf -o /dev/null http://localhost:3002 2>&1 && break
  sleep 2
done

curl -s http://localhost:8101/health; echo

# 5. Open browser
(xdg-open http://localhost:3002 >/dev/null 2>&1 || firefox http://localhost:3002 >/dev/null 2>&1 &) 
echo "🌐 Opened http://localhost:3002"
