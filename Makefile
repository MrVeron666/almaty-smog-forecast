# Короткие команды для Linux/macOS. На Windows те же команды есть в README.

.PHONY: install demo serve web dev test live

install:
	cd backend && pip install -r requirements-dev.txt
	cd frontend && npm ci

demo:            ## синтетические данные + обучение + прогноз (2–4 минуты)
	cd backend && python -m smog demo

web:             ## собрать сайт в frontend/dist (его раздаёт FastAPI)
	cd frontend && npm run build

serve:           ## API и сайт на http://127.0.0.1:8000
	cd backend && python -m smog serve

dev:             ## режим разработки: сайт с горячей перезагрузкой на :5173
	cd frontend && npm run dev

test:
	cd backend && pytest -q

live:            ## реальные данные: история за 120 дней, обучение, первый прогноз
	cd backend && SMOG_MODE=live python -m smog backfill --days 120
	cd backend && SMOG_MODE=live python -m smog train
	cd backend && SMOG_MODE=live python -m smog forecast
