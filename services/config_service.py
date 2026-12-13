import json
import os
from typing import Any, Dict, Optional, Tuple

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')


class ConfigService:
    """
    Dedicated domain service managing configuration persistence (config.json).
    Thread-safe and decoupled from Flask request lifecycles.
    """

    @classmethod
    def get_config_path(cls) -> str:
        return os.path.abspath(CONFIG_FILE)

    @classmethod
    def load_config(cls) -> Dict[str, Any]:
        """
        Loads the persistent configuration dictionary.
        Returns a dictionary with 'image_folder', 'video_folder', 'performance_profile', and 'multi_image_default'.
        """
        if not os.path.exists(CONFIG_FILE):
            return {
                'image_folder': '',
                'video_folder': '',
                'performance_profile': 'max_speed',
                'multi_image_default': False
            }
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return {
                    'image_folder': str(data.get('image_folder', '')).strip(),
                    'video_folder': str(data.get('video_folder', '')).strip(),
                    'performance_profile': str(data.get('performance_profile', 'max_speed')).strip() or 'max_speed',
                    'multi_image_default': bool(data.get('multi_image_default', False))
                }
        except Exception:
            return {
                'image_folder': '',
                'video_folder': '',
                'performance_profile': 'max_speed',
                'multi_image_default': False
            }

    @classmethod
    def save_config(
        cls,
        image_folder: str,
        video_folder: str,
        performance_profile: Optional[str] = None,
        multi_image_default: Optional[bool] = None
    ) -> None:
        """
        Persists image_folder, video_folder, performance_profile, and multi_image_default into config.json.
        """
        current = cls.load_config()
        resolved_multi = (
            bool(multi_image_default)
            if multi_image_default is not None
            else bool(current.get('multi_image_default', False))
        )
        cfg = {
            'image_folder': image_folder.strip(),
            'video_folder': video_folder.strip(),
            'performance_profile': (performance_profile or current.get('performance_profile') or 'max_speed').strip(),
            'multi_image_default': resolved_multi
        }
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=4)

    @classmethod
    def get_multi_image_default(cls) -> bool:
        """
        Returns whether batch multi-image mode is enabled by default across sessions.
        """
        return bool(cls.load_config().get('multi_image_default', False))

    @classmethod
    def set_multi_image_default(cls, enabled: bool) -> bool:
        """
        Persists the user's global multi-image default preference into config.json.
        """
        cfg = cls.load_config()
        val = bool(enabled)
        cls.save_config(
            cfg.get('image_folder', ''),
            cfg.get('video_folder', ''),
            performance_profile=cfg.get('performance_profile'),
            multi_image_default=val
        )
        return val

    @classmethod
    def get_performance_profile(cls) -> str:
        """
        Returns the active performance profile ('max_speed' or 'balanced').
        """
        return cls.load_config().get('performance_profile', 'max_speed')

    @classmethod
    def set_performance_profile(cls, profile: str) -> None:
        """
        Updates the performance profile in config.json.
        """
        cfg = cls.load_config()
        cls.save_config(cfg.get('image_folder', ''), cfg.get('video_folder', ''), performance_profile=profile)

    @classmethod
    def get_configured_folders(cls) -> Tuple[str, str]:
        """
        Convenience accessor returning (image_folder, video_folder).
        """
        cfg = cls.load_config()
        return cfg.get('image_folder', ''), cfg.get('video_folder', '')

