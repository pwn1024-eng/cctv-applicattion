cd ~/cctv-application
docker compose -f docker-compose.yml -f docker-compose.hpnet.yml restart
docker compose -f docker-compose.yml -f docker-compose.hpnet.yml ps


docker compose -f docker-compose.yml -f docker-compose.hpnet.yml up -d --build