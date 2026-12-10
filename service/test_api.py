import unittest
from pydantic import ValidationError

from service.api import SkiProfile
from service.test_recommendations import PROFILE

from fastapi.testclient import TestClient
from service.api import app

from unittest.mock import patch

class ApiTests(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app) # crée un client permettant de simuler des requêtes HTTP vers le backend.

    # vérifie que la requête a bien été envoyé
    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_feedback_invalid_token(self):
        response = self.client.post(
            "/feedback",
            json={
                "token": "a" * 60,
                "rating": 1,
                "consent": True
            }
        )
        self.assertEqual(response.status_code, 400)

    def test_feedback_without_consent(self):
        response = self.client.post(
            "/feedback",
            json={
                "token": "a" * 60,
                "rating": 1,
                "consent": False
            }
        )
        self.assertEqual(response.status_code, 422)

    def test_feedback_invalid_rating(self):
        response = self.client.post(
            "/feedback",
            json={
                "token": "a" * 60,
                "rating": 2,
                "consent": True
            }
        )

        self.assertEqual(response.status_code, 422)

    def test_feedback_success(self):
        with patch(
            "service.api.learner.feedback",
            return_value={"active": False}
        ):
            response = self.client.post(
                "/feedback",
                json={
                    "token": "a" * 60,
                    "rating": 1,
                    "consent": True
                }
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["saved"])

class ProfileTests(unittest.TestCase):

    def test_valid_profile(self):
        profile = SkiProfile(**PROFILE)
        self.assertEqual(profile.taille_cm, 178)

    def test_negative_weight(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, poids_kg=-10))

    def test_height_too_low(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, taille_cm=139))

    def test_height_too_high(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, taille_cm=211))

    def test_invalid_level(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, niveau=5))

    def test_negative_budget(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, budget=-100))

    def test_minor_profile(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, adulte=False))

    def test_unknown_discipline(self):
        with self.assertRaises(ValidationError):
            SkiProfile(**dict(PROFILE, discipline="velo"))


if __name__ == "__main__":
    unittest.main()