"""Evaluate voluntary real feedback; no synthetic training examples are created."""
import json
import os
from pathlib import Path
from .learning import PreferenceLearner


if __name__ == "__main__":
    learner = PreferenceLearner(os.environ.get('SKING_STATE_DIR', Path(__file__).resolve().parents[1] / 'var'))
    print(json.dumps(learner.train(), ensure_ascii=False, indent=2))
