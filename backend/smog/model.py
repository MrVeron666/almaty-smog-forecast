"""Модель: квантильный градиентный бустинг на 48 часов вперёд и честная оценка.

Предсказываем не одно число, а три квантиля — p10, p50 и p90: «скорее всего
будет p50, и с вероятностью 80 % — между p10 и p90». Обучаем на log(1 + PM2.5):
квантили не меняются при монотонном преобразовании, а ошибки на пиках
перестают доминировать.

Квантили бустинга на новых данных оказываются слишком узкими: соседние часы
почти одинаковы, и модель «запоминает» обучающую выборку. Поэтому после
обучения каждый квантиль калибруется на последних двух неделях, которых модель
не видела: к прогнозу (в лог-шкале) прибавляется сдвиг, при котором на этих днях
ровно 10 % / 50 % / 90 % факта лежит ниже p10 / p50 / p90. Сдвиги свои для
каждого диапазона горизонтов — ошибка растёт с заблаговременностью.

Оценка — только на последних неделях, которые модель не видела (разбиение
по времени, с зазором 48 часов, чтобы цели обучения не залезали в тест).
Сравниваем с тремя простыми прогнозами:
  * «как сейчас» (persistence) — через h часов будет то же, что сейчас;
  * CAMS — глобальная модель как есть;
  * CAMS с поправкой — CAMS, умноженный на текущее отношение «датчики / CAMS».
"""
import json
import time
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from smog import aqi
from smog.config import HOUR
from smog.dataset import Data
from smog.features import TRAIN_HORIZONS, build, feature_columns

QUANTILES = (0.1, 0.5, 0.9)
BUCKETS = ((1, 6), (7, 12), (13, 24), (25, 48))
MIN_TEST_DAYS = 10
CALIBRATION_DAYS = 14
ISSUE_STRIDE = 2  # соседние часы выпуска почти одинаковы — для обучения берём каждый второй


SMOG_LEVEL = 35.5  # с этого уровня PM2.5 вредно для чувствительных групп


def _bucket(horizon: np.ndarray) -> np.ndarray:
    edges = np.array([hi for _, hi in BUCKETS[:-1]])
    return np.searchsorted(edges, horizon, side="left")


def _regime(frame: pd.DataFrame) -> np.ndarray:
    """0 — воздух сейчас чистый, 1 — сейчас смог. В смог ошибки заметно больше."""
    return (frame["pm_now"].to_numpy() >= SMOG_LEVEL).astype(int)


@dataclass
class Bundle:
    models: dict[float, HistGradientBoostingRegressor]
    features: list[str]
    info: dict
    offsets: np.ndarray | None = None  # [диапазон горизонтов, режим, квантиль], лог-шкала

    def raw_log(self, frame: pd.DataFrame) -> np.ndarray:
        X = frame[self.features]
        return np.column_stack([self.models[q].predict(X) for q in QUANTILES])

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """Квантили в мкг/м³, столбцы p10, p50, p90, без пересечений."""
        preds = self.raw_log(frame)
        if self.offsets is not None:
            preds = preds + self.offsets[_bucket(frame["horizon"].to_numpy()), _regime(frame)]
        preds = np.sort(preds, axis=1)  # квантили, обученные отдельно, иногда пересекаются
        return np.clip(np.expm1(preds), 0, None)

    def calibrate(self, calib: pd.DataFrame) -> None:
        """Сдвиги квантилей по отложенным неделям (конформная калибровка).

        Отдельно для каждого диапазона горизонтов и для двух режимов — чистый воздух / смог.
        Если строк какого-то режима мало, берётся сдвиг по всему диапазону горизонтов.
        """
        residual = np.log1p(calib["y"].to_numpy())[:, None] - self.raw_log(calib)
        bucket, regime = _bucket(calib["horizon"].to_numpy()), _regime(calib)

        def offsets_for(rows: np.ndarray) -> list[float]:
            return [float(np.quantile(rows[:, j], q)) for j, q in enumerate(QUANTILES)]

        offsets = np.zeros((len(BUCKETS), 2, len(QUANTILES)))
        for b in range(len(BUCKETS)):
            in_bucket = bucket == b
            if in_bucket.sum() < 50:
                continue
            fallback = offsets_for(residual[in_bucket])
            for r in (0, 1):
                rows = residual[in_bucket & (regime == r)]
                offsets[b, r] = offsets_for(rows) if len(rows) >= 200 else fallback
        self.offsets = offsets

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, directory / "model.joblib", compress=3)

    @staticmethod
    def load(directory: Path) -> "Bundle":
        return joblib.load(directory / "model.joblib")


def _model(quantile: float, categorical: list[bool]) -> HistGradientBoostingRegressor:
    # Ранняя остановка у HGBR берёт валидацию случайными строками, а соседние часы почти
    # одинаковы — такая валидация «подглядывает». Поэтому число итераций фиксированное.
    return HistGradientBoostingRegressor(
        loss="quantile", quantile=quantile, learning_rate=0.05, max_iter=350, max_leaf_nodes=31,
        min_samples_leaf=100, l2_regularization=1.0, categorical_features=categorical,
        early_stopping=False, random_state=0,
    )


def _fit(frame: pd.DataFrame, features: list[str]) -> dict[float, HistGradientBoostingRegressor]:
    categorical = [name == "district_code" for name in features]
    X, y = frame[features], np.log1p(frame["y"].to_numpy())
    return {q: _model(q, categorical).fit(X, y) for q in QUANTILES}


def train(data: Data, mode: str, out_dir: Path, log=print) -> dict:
    started = time.time()
    issue_rows = np.arange(0, len(data.grid.ts), ISSUE_STRIDE)
    frame = build(data.grid, data.obs, data.weather, data.cams, data.elevations, TRAIN_HORIZONS,
                  issue_rows=issue_rows)
    frame = frame[frame["y"].notna() & frame["pm_now"].notna()].reset_index(drop=True)
    if len(frame) < 5000:
        raise RuntimeError(f"Слишком мало данных для обучения: {len(frame)} строк. Нужно хотя бы 2–3 недели истории.")
    features = feature_columns(frame)

    last = frame["issue_ts"].max()
    span_days = (last - frame["issue_ts"].min()) / 86400
    test_days = max(MIN_TEST_DAYS, span_days * 0.2)
    gap = 48 * HOUR  # цели (t + 48 ч) не должны залезать в следующий отрезок

    # 1) Честная оценка: обучение | калибровка | тест — строго по времени
    test_start = int(last - test_days * 86400)
    calib_start = test_start - CALIBRATION_DAYS * 86400
    train_part = frame[frame["target_ts"] < calib_start - gap]
    history = frame[frame["issue_ts"] >= calib_start]
    log(f"Оценка: обучение {len(train_part):,} строк, тест {int((history['issue_ts'] >= test_start).sum()):,} "
        f"строк ({test_days:.0f} последних дней)")
    bundle = Bundle(_fit(train_part, features), features, {})
    metrics = evaluate(bundle, history, test_start)
    metrics["test_days"] = round(test_days, 1)

    # 2) Рабочая модель: учится на всём, кроме последних двух недель, на них калибруется
    log("Обучаю рабочую модель на всех данных, кроме последних двух недель (на них — калибровка)…")
    final_calib_start = last - CALIBRATION_DAYS * 86400
    final = Bundle(_fit(frame[frame["target_ts"] < final_calib_start - gap], features), features, {
        "mode": mode,
        "trained_at": int(time.time()),
        "data_from": int(frame["issue_ts"].min()),
        "data_to": int(frame["target_ts"].max()),
        "rows": len(frame),
        "seconds": round(time.time() - started, 1),
    })
    final.calibrate(frame[frame["issue_ts"] >= final_calib_start])
    final.save(out_dir)
    metrics["info"] = final.info
    (out_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


def rolling_predict(bundle: Bundle, history: pd.DataFrame, test_start: int, step_days: int = 7) -> pd.DataFrame:
    """Прогнозы на тестовый период так, как они выпускались бы в эксплуатации.

    Модель не переобучается, но раз в неделю калибровка пересчитывается по ошибкам
    последних 14 дней — по тем часам, факт для которых к этому моменту уже известен.
    """
    test = history[history["issue_ts"] >= test_start]
    preds = np.full((len(test), len(QUANTILES)), np.nan)
    issue = test["issue_ts"].to_numpy()
    for week in range(test_start, int(issue.max()) + 1, step_days * 86400):
        calib = history[(history["issue_ts"] >= week - CALIBRATION_DAYS * 86400) & (history["target_ts"] < week)]
        bundle.calibrate(calib)
        rows = (issue >= week) & (issue < week + step_days * 86400)
        if rows.any():
            preds[rows] = bundle.predict(test[rows])
    return test.assign(p10=preds[:, 0], p50=preds[:, 1], p90=preds[:, 2])


def evaluate(bundle: Bundle, history: pd.DataFrame, test_start: int) -> dict:
    test = rolling_predict(bundle, history, test_start)
    preds = test[["p10", "p50", "p90"]].to_numpy()
    y = test["y"].to_numpy()
    p10, p50, p90 = preds.T
    cams_t = test["t_cams"].to_numpy()
    corrected = cams_t * np.exp(test["bias_mean24"].to_numpy())
    candidates = {
        "model": p50,
        "persistence": test["persistence"].to_numpy(),
        "cams": cams_t,
        "cams_corrected": corrected,
    }
    horizon = test["horizon"].to_numpy()
    true_cat = np.array([c.key if (c := aqi.category(v)) else "" for v in y])

    def summarize(mask: np.ndarray) -> dict:
        row = {"n": int(mask.sum())}
        for name, pred in candidates.items():
            ok = mask & np.isfinite(pred)
            row[f"mae_{name}"] = round(float(np.mean(np.abs(pred[ok] - y[ok]))), 2) if ok.any() else None
        row["skill_vs_persistence"] = (round(1 - row["mae_model"] / row["mae_persistence"], 3)
                                       if row["mae_persistence"] else None)
        row["coverage_80"] = round(float(np.mean((y[mask] >= p10[mask]) & (y[mask] <= p90[mask]))), 3)
        pred_cat = np.array([c.key if (c := aqi.category(v)) else "" for v in p50[mask]])
        row["category_hit"] = round(float(np.mean(pred_cat == true_cat[mask])), 3)
        return row

    by_bucket = []
    for lo, hi in BUCKETS:
        mask = (horizon >= lo) & (horizon <= hi)
        if mask.any():
            by_bucket.append({"hours": f"{lo}–{hi}", **summarize(mask)})
    by_district = {d: summarize(test["district"].to_numpy() == d) for d in sorted(test["district"].unique())}
    smog_hours = y >= SMOG_LEVEL
    return {
        "overall": summarize(np.ones(len(test), dtype=bool)),
        "by_horizon": by_bucket,
        "by_district": by_district,
        # отдельно — часы, когда реально был смог: именно в них прогноз нужнее всего
        "smog_hours": summarize(smog_hours) if smog_hours.any() else None,
    }
