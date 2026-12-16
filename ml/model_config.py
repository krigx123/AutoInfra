"""
AutoInfra: Model Configuration for PyTorch Autoencoder
Project: AI-Driven Predictive Maintenance and Compliance Assistant
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class AutoencoderConfig:
    # Feature settings
    features: List[str] = field(default_factory=lambda: ["rms", "kurtosis", "peak_to_peak"])
    scaled_features: List[str] = field(
        default_factory=lambda: ["rms_scaled", "kurtosis_scaled", "peak_to_peak_scaled"]
    )
    metadata_cols: List[str] = field(
        default_factory=lambda: ["timestamp", "machine_id", "sensor_id", "bearing_id", "channel"]
    )
    bearings: List[str] = field(
        default_factory=lambda: ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
    )

    # Architecture
    input_dim: int = 3
    hidden_dim: int = 6
    latent_dim: int = 2
    output_dim: int = 3
    activation: str = "leaky_relu"  # 'leaky_relu' or 'relu'
    negative_slope: float = 0.1
    dropout_rate: float = 0.0

    # Training parameters
    learning_rate: float = 0.001
    batch_size: int = 16
    epochs: int = 150
    early_stopping_patience: int = 15
    weight_decay: float = 1e-5
    random_seed: int = 42

    # Threshold strategies
    threshold_percentile: float = 99.0
    robust_z_multiplier: float = 3.0
    iqr_multiplier: float = 1.5

    # Directory paths
    # Repository root (override with AUTOINFRA_HOME); was a hard-coded /home/ashis path.
    base_dir: Path = Path(os.environ.get("AUTOINFRA_HOME", Path(__file__).resolve().parent.parent))
    data_dir: Path = base_dir / "data" / "processed"
    models_dir: Path = base_dir / "outputs" / "models"
    predictions_dir: Path = base_dir / "outputs" / "predictions"
    eval_dir: Path = base_dir / "outputs" / "evaluation"

    def __post_init__(self):
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.predictions_dir.mkdir(parents=True, exist_ok=True)
        self.eval_dir.mkdir(parents=True, exist_ok=True)


DEFAULT_CONFIG = AutoencoderConfig()

