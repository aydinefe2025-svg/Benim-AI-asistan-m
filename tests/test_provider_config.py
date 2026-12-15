"""Credentials must be checked independently and never printed."""
import unittest
from core.provider_config import available_providers


class ProviderConfigTests(unittest.TestCase):
    def test_only_google_key_is_sufficient(self):
        self.assertEqual(
            available_providers({"GOOGLE_API_KEY": "a-private-value"}),
            ("Google Gemini (hesap kotası uygulanır)",),
        )

    def test_only_groq_key_is_sufficient(self):
        self.assertEqual(
            available_providers({"GROQ_API_KEY": "a-private-value"}),
            ("Groq GPT-OSS (sağlayıcı kotası uygulanır)",),
        )

    def test_openrouter_is_listed_only_when_its_key_is_present(self):
        self.assertEqual(
            available_providers({"OPENROUTER_API_KEY": "private"}),
            ("OpenRouter ücretsiz model havuzu (50 istek/gün sınırı)",),
        )

    def test_missing_or_blank_keys_are_not_available(self):
        self.assertEqual(available_providers({}), ())
        self.assertEqual(available_providers({"GOOGLE_API_KEY": "   "}), ())

    def test_local_models_are_available_without_credentials(self):
        self.assertEqual(
            available_providers({}, ["qwen3:8b"]),
            ("Ollama (Yerel): qwen3:8b",),
        )

    def test_lora_is_listed_only_when_the_local_service_is_verified(self):
        self.assertEqual(
            available_providers({}, trained_lora_available=True),
            ("LoRA (Yerel · Qwen3-8B deneysel)",),
        )
        self.assertEqual(available_providers({}), ())

    def test_unavailable_secret_storage_is_graceful(self):
        class NoFile:
            def __getitem__(self, key):
                raise FileNotFoundError("No secrets file")
        self.assertEqual(available_providers(NoFile()), ())




class WorkspaceProviderTests(unittest.TestCase):
    def test_local_precedes_all_remote_choices(self):
        from core.provider_config import OFFLINE_WORKSPACE, workspace_provider_options
        providers = available_providers(
            {"GROQ_API_KEY": "secret", "GOOGLE_API_KEY": "secret",
             "OPENROUTER_API_KEY": "secret"}, ["qwen3:8b"])
        result = workspace_provider_options(providers)
        self.assertEqual(result[:2], ("Ollama (Yerel): qwen3:8b", OFFLINE_WORKSPACE))
        self.assertEqual(set(result[2:]), set(providers[:-1]))

    def test_installed_qwen3_precedes_small_model_regardless_of_tag_order(self):
        from core.provider_config import OFFLINE_WORKSPACE, workspace_provider_options
        providers = available_providers({"GROQ_API_KEY": "fixture"},
                                       ["smollm2:135m", "qwen3:8b"])
        result = workspace_provider_options(providers)
        self.assertEqual(result[:3], ("Ollama (Yerel): qwen3:8b",
                                     "Ollama (Yerel): smollm2:135m",
                                     OFFLINE_WORKSPACE))
        self.assertIn("Groq", result[3])

    def test_preferred_model_absent_keeps_other_local_choices(self):
        from core.provider_config import OFFLINE_WORKSPACE, workspace_provider_options
        providers = available_providers({}, ["smollm2:135m", "other:1b"])
        self.assertEqual(workspace_provider_options(providers),
                         (*providers, OFFLINE_WORKSPACE))

    def test_unavailable_local_inference_does_not_default_to_cloud(self):
        from core.provider_config import OFFLINE_WORKSPACE, workspace_provider_options
        self.assertEqual(workspace_provider_options(()), (OFFLINE_WORKSPACE,))
        self.assertEqual(workspace_provider_options(available_providers(
            {"GROQ_API_KEY": "secret"}))[0], OFFLINE_WORKSPACE)

    def test_local_and_modelsiz_modes_do_not_pass_cloud_keys_to_router(self):
        from core.provider_config import (OFFLINE_WORKSPACE, workspace_model_enabled,
                                          workspace_router_credentials)
        creds = {"OPENROUTER_API_KEY": "secret", "GROQ_API_KEY": "secret"}
        self.assertFalse(workspace_model_enabled(OFFLINE_WORKSPACE))
        self.assertTrue(workspace_model_enabled("Ollama (Yerel): qwen3:8b"))
        for selected in ("Ollama (Yerel): qwen3:8b",
                         "LoRA (Yerel · Qwen3-8B deneysel)", OFFLINE_WORKSPACE):
            self.assertEqual(workspace_router_credentials(selected, creds), {})
        self.assertEqual(workspace_router_credentials("Groq GPT-OSS", creds), creds)
        self.assertEqual(len(creds), 2)


if __name__ == "__main__":
    unittest.main()

