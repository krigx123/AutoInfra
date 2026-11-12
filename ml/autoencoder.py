"""
AutoInfra: Compact Fully-Connected PyTorch Autoencoder Architecture
Academic Project: AI-Driven Predictive Maintenance and Compliance Assistant
"""

import torch
import torch.nn as nn
from typing import Dict, Any, Tuple


class VibrationAutoencoder(nn.Module):
    """
    Compact Fully Connected Autoencoder for vibration feature reconstruction.
    
    Architecture:
      Input (input_dim=3: rms, kurtosis, peak_to_peak)
      -> Linear(3 -> hidden_dim)
      -> Activation (LeakyReLU / ReLU)
      -> Linear(hidden_dim -> latent_dim) [Bottleneck compression]
      -> Linear(latent_dim -> hidden_dim)
      -> Activation (LeakyReLU / ReLU)
      -> Linear(hidden_dim -> output_dim=3) [Reconstruction]
      
    Justification for compact design:
      With ~295 training samples per bearing, deep architectures risk severe
      overfitting and memorization. A 3 -> 6 -> 2 -> 6 -> 3 network has exactly
      77 trainable parameters, creating a strong bottleneck constraint while
      allowing non-linear reconstruction of multi-attribute vibration patterns.
    """

    def __init__(
        self,
        input_dim: int = 3,
        hidden_dim: int = 6,
        latent_dim: int = 2,
        output_dim: int = 3,
        activation: str = "leaky_relu",
        negative_slope: float = 0.1,
        dropout_rate: float = 0.0,
    ):
        super().__init__()
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.latent_dim = latent_dim
        self.output_dim = output_dim
        self.activation_name = activation

        # Activation selection
        if activation.lower() == "leaky_relu":
            act_fn = nn.LeakyReLU(negative_slope=negative_slope)
        elif activation.lower() == "relu":
            act_fn = nn.ReLU()
        elif activation.lower() == "elu":
            act_fn = nn.ELU()
        else:
            raise ValueError(f"Unsupported activation: {activation}")

        # Encoder
        encoder_modules = [
            nn.Linear(input_dim, hidden_dim),
            act_fn,
        ]
        if dropout_rate > 0.0:
            encoder_modules.append(nn.Dropout(p=dropout_rate))
        encoder_modules.append(nn.Linear(hidden_dim, latent_dim))
        self.encoder = nn.Sequential(*encoder_modules)

        # Decoder
        decoder_modules = [
            nn.Linear(latent_dim, hidden_dim),
            act_fn,
        ]
        if dropout_rate > 0.0:
            decoder_modules.append(nn.Dropout(p=dropout_rate))
        decoder_modules.append(nn.Linear(hidden_dim, output_dim))
        self.decoder = nn.Sequential(*decoder_modules)

    def encode(self, x: torch.Tensor) -> torch.Tensor:
        """Maps input feature space to latent bottleneck representation."""
        return self.encoder(x)

    def decode(self, z: torch.Tensor) -> torch.Tensor:
        """Reconstructs input feature space from latent representation."""
        return self.decoder(z)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        Forward pass returning both the reconstructed tensor and the latent embedding.
        """
        latent = self.encode(x)
        reconstruction = self.decode(latent)
        return reconstruction, latent

    def count_parameters(self) -> int:
        """Returns total number of trainable model parameters."""
        return sum(p.numel() for p in self.parameters() if p.requires_grad)

    def get_architecture_summary(self) -> Dict[str, Any]:
        """Provides a structured dictionary summary of model layers and parameter counts."""
        layers = []
        for name, param in self.named_parameters():
            layers.append({
                "name": name,
                "shape": list(param.shape),
                "param_count": param.numel(),
            })
        return {
            "input_dim": self.input_dim,
            "hidden_dim": self.hidden_dim,
            "latent_dim": self.latent_dim,
            "output_dim": self.output_dim,
            "activation": self.activation_name,
            "total_parameters": self.count_parameters(),
            "layers": layers,
        }

