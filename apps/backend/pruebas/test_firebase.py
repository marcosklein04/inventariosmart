"""Los certificados con los que se verifica el token."""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from inventario import firebase


@override_settings(FIREBASE_PROJECT_ID="proyecto")
class Certificados(SimpleTestCase):
    def verificar(self, estado):
        """Verifica dos tokens inventados. Devuelve las llamadas a Google."""
        pedir = mock.Mock(return_value=SimpleNamespace(status=estado, data=b"{}"))
        with (
            mock.patch.dict(firebase._certificados, vence=0.0, respuesta=None),
            mock.patch("google.auth.transport.requests.Request", return_value=pedir),
        ):
            for _ in range(2):
                with self.assertRaises(Exception):
                    firebase.verificar("a.b.c")
        return pedir.call_args_list

    def test_1_un_token_inventado_no_cuesta_una_llamada_a_google(self):
        llamadas = self.verificar(200)
        self.assertEqual(len(llamadas), 1)
        self.assertLessEqual(llamadas[0].kwargs["timeout"], 10)

    def test_2_una_falla_de_google_no_se_guarda(self):
        self.assertEqual(len(self.verificar(500)), 2)
