"""Preference learning from voluntary signed decisions, never synthetic events.

The model adjusts ranking by at most 8% and cannot change eligibility gates.
Validation holds out entire profiles, including their alternative products.
"""
import base64
import fcntl
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

FEATURE_VERSION, FEATURE_COUNT = 3, 15
LEARNED_WEIGHT = .08
MIN_FEEDBACK, MIN_GROUPS, MIN_CLASS = 200, 40, 40
logger = logging.getLogger(__name__)


class PreferenceLearner:
    def __init__(self, state_dir):
        self.directory = Path(state_dir)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database = self.directory / 'feedback.sqlite3'
        self.model_path = self.directory / f'preference_v{FEATURE_VERSION}.joblib'
        key_file = self.directory / 'signing.key'
        try:
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'wb') as file:
                file.write(secrets.token_bytes(32))
        self.key = key_file.read_bytes()
        if len(self.key) != 32:
            raise RuntimeError('Invalid local signing key; refusing to issue feedback tokens')
        with self.connection() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS feedback (
                token_id TEXT PRIMARY KEY, profile_group TEXT NOT NULL,
                features TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating IN (0,1)),
                feature_version INTEGER NOT NULL, created_at REAL NOT NULL)''')
        self.active, self.model, self.metrics = False, None, None
        self._model_mtime, self._last_attempt = None, 0
        self._lock = threading.RLock()
        self._load()

    def connection(self):
        return sqlite3.connect(self.database, timeout=10)

    def _load(self):
        path = self.model_path
        if not path.exists() or self._model_mtime == path.stat().st_mtime_ns:
            return
        try:
            import joblib
            artifact = joblib.load(path)
            if artifact['feature_version'] == FEATURE_VERSION:
                self.model, self.metrics = artifact['model'], artifact['metrics']
                self.active, self._model_mtime = True, path.stat().st_mtime_ns
        except Exception:
            logger.exception('Could not load local preference model')

    def predict(self, features):
        with self._lock:
            self._load()
            return float(self.model.predict_proba([features])[0, 1]) if self.active else None

    def status(self):
        with self.connection() as c:
            count, groups = c.execute('SELECT COUNT(*),COUNT(DISTINCT profile_group) FROM feedback WHERE feature_version=?', (FEATURE_VERSION,)).fetchone()
        return {'active': self.active, 'feedback_count': count, 'profile_groups': groups,
                'minimum_feedback': MIN_FEEDBACK, 'minimum_profile_groups': MIN_GROUPS,
                'status': 'active' if self.active else 'collecting_feedback',
                'message': 'Classement ajusté par des retours évalués.' if self.active else
                    'Classement explicable actif. L’apprentissage attend assez d’avis volontaires et une évaluation favorable.',
                'metrics': self.metrics}

    def token(self, setup_id, features, profile_group):
        if len(features) != FEATURE_COUNT:
            raise ValueError('Invalid feature count')
        payload = {'id': secrets.token_hex(16), 'setup': setup_id, 'features': features,
                   'group': hmac.new(self.key, profile_group.encode(), hashlib.sha256).hexdigest(),
                   'version': FEATURE_VERSION, 'issued': int(time.time())}
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode().rstrip('=')
        return encoded + '.' + hmac.new(self.key, encoded.encode(), hashlib.sha256).hexdigest()

    def feedback(self, token, rating):
        try:
            encoded, signature = token.split('.')
            expected = hmac.new(self.key, encoded.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError('Signature invalide.')
            payload = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
            if not 0 <= time.time() - payload['issued'] <= 86400:
                raise ValueError('Ce retour a expiré. Relancez une sélection.')
            if payload['version'] != FEATURE_VERSION or len(payload['features']) != FEATURE_COUNT:
                raise ValueError('Version de sélection expirée.')
            if rating not in (0, 1):
                raise ValueError('Avis invalide.')
        except (ValueError, KeyError, TypeError, UnicodeError) as error:
            raise ValueError(str(error) or 'Retour invalide.') from error
        with self.connection() as c:
            if c.execute('SELECT COUNT(*) FROM feedback WHERE profile_group=? AND feature_version=?',
                         (payload['group'], FEATURE_VERSION)).fetchone()[0] >= 6:
                raise ValueError('Assez d’avis ont déjà été enregistrés pour ce profil.')
            try:
                c.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?)', (payload['id'], payload['group'], json.dumps(payload['features']), rating, FEATURE_VERSION, time.time()))
            except sqlite3.IntegrityError as error:
                raise ValueError('Un avis a déjà été enregistré pour cette proposition.') from error
        return self.status()

    def train(self):
        with (self.directory / '.training.lock').open('w') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return {'promoted': False, 'reason': 'training_in_progress'}
            with self.connection() as c:
                rows = c.execute('SELECT profile_group,features,rating,created_at FROM feedback WHERE feature_version=? ORDER BY created_at', (FEATURE_VERSION,)).fetchall()
            groups = list(dict.fromkeys(row[0] for row in rows))
            if len(rows) < MIN_FEEDBACK or len(groups) < MIN_GROUPS or min(sum(r[2] == label for r in rows) for label in (0, 1)) < MIN_CLASS:
                return {'promoted': False, 'reason': 'insufficient_real_feedback', 'count': len(rows)}
            previous_evaluation = self.directory / f'last_evaluation_v{FEATURE_VERSION}.json'
            if previous_evaluation.exists():
                try:
                    previous = json.loads(previous_evaluation.read_text())
                except (ValueError, OSError):
                    previous = {'training_feedback': 0, 'validation_feedback': 0}
                if len(rows) < previous['training_feedback'] + previous['validation_feedback'] + 20:
                    return {'promoted': False, 'reason': 'waiting_for_new_feedback'}
            validation_groups = set(groups[-max(8, len(groups) // 5):])
            train = [r for r in rows if r[0] not in validation_groups]
            validation = [r for r in rows if r[0] in validation_groups]
            if any(sum(r[2] == label for r in part) < 8 for label in (0, 1) for part in (train, validation)):
                return {'promoted': False, 'reason': 'holdout_not_diverse_enough'}
            import joblib
            import numpy as np
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler, PolynomialFeatures
            from sklearn.linear_model import LogisticRegression
            from sklearn.metrics import log_loss, roc_auc_score
            x = np.array([json.loads(r[1]) for r in train], dtype=float)
            y = np.array([r[2] for r in train])
            vx = np.array([json.loads(r[1]) for r in validation], dtype=float)
            vy = np.array([r[2] for r in validation])
            model = make_pipeline(PolynomialFeatures(degree=2, include_bias=False), StandardScaler(), LogisticRegression(C=.1, max_iter=500))
            baseline = make_pipeline(StandardScaler(), LogisticRegression(C=.1, max_iter=500))
            model.fit(x, y)
            baseline.fit(x[:, -1:], y)
            learned = model.predict_proba(vx)[:, 1]
            baseline_probabilities = baseline.predict_proba(vx[:, -1:])[:, 1]
            probabilities = (1 - LEARNED_WEIGHT) * baseline_probabilities + LEARNED_WEIGHT * learned
            loss, baseline_loss = float(log_loss(vy, probabilities)), float(log_loss(vy, baseline_probabilities))
            hybrid_score = (1 - LEARNED_WEIGHT) * vx[:, -1] + LEARNED_WEIGHT * learned
            auc = float(roc_auc_score(vy, hybrid_score))
            baseline_auc = float(roc_auc_score(vy, vx[:, -1]))
            metrics = {'training_feedback': len(train), 'validation_feedback': len(validation),
                       'training_groups': len(groups) - len(validation_groups), 'validation_groups': len(validation_groups),
                       'log_loss': loss, 'baseline_log_loss': baseline_loss, 'auc': auc, 'baseline_auc': baseline_auc,
                       'trained_at': time.time(), 'data_kind': 'voluntary_preference_feedback'}
            promoted = auc >= .65 and auc >= baseline_auc and loss < baseline_loss * .98
            with self._lock:
                self._load()
                if self.active:
                    incumbent = self.model.predict_proba(vx)[:, 1]
                    incumbent_loss = float(log_loss(vy, (1 - LEARNED_WEIGHT) * baseline_probabilities + LEARNED_WEIGHT * incumbent))
                    metrics['incumbent_log_loss'] = incumbent_loss
                    incumbent_auc = float(roc_auc_score(vy, (1 - LEARNED_WEIGHT) * vx[:, -1] + LEARNED_WEIGHT * incumbent))
                    metrics['incumbent_auc'] = incumbent_auc
                    promoted = promoted and loss < incumbent_loss and auc >= incumbent_auc
            evaluation_tmp = previous_evaluation.with_suffix('.tmp')
            evaluation_tmp.write_text(json.dumps(dict(metrics, promoted=promoted), indent=2))
            evaluation_tmp.replace(previous_evaluation)
            if promoted:
                temporary = self.model_path.with_suffix('.tmp')
                joblib.dump({'feature_version': FEATURE_VERSION, 'model': model, 'metrics': metrics}, temporary)
                temporary.replace(self.model_path)
                with self._lock:
                    self._load()
            return {'promoted': promoted, 'reason': 'holdout_improvement' if promoted else 'no_validated_improvement', 'metrics': metrics}

    def maybe_train(self):
        if time.monotonic() - self._last_attempt < 3600:
            return
        self._last_attempt = time.monotonic()
        try:
            self.train()
        except Exception:
            logger.exception('Preference training failed; previous ranking retained')
