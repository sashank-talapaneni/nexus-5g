"""CausalAttentionGRU (T23).

A 2-layer GRU over a 12-step window, then temporal multi-head self-attention with a causal mask
(a step only attends to itself and earlier steps), LayerNorm with a residual connection, and a
sigmoid head on the last step. "Causal" refers to the attention mask, not to causal inference.
There is no graph message passing: each node window is scored on its own.
"""

import torch
from torch import nn

from .features import N_CHANNELS


class CausalAttentionGRU(nn.Module):
    def __init__(
        self,
        n_features: int = N_CHANNELS,
        hidden: int = 48,
        layers: int = 2,
        heads: int = 4,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.gru = nn.GRU(
            n_features, hidden, layers, batch_first=True, dropout=dropout if layers > 1 else 0.0
        )
        self.norm_in = nn.LayerNorm(hidden)
        self.attn = nn.MultiheadAttention(hidden, heads, batch_first=True, dropout=dropout)
        self.norm_out = nn.LayerNorm(hidden)
        self.head = nn.Linear(hidden, 1)

    def forward(
        self, x: torch.Tensor, return_attention: bool = False
    ) -> tuple[torch.Tensor, torch.Tensor | None]:
        """Returns (logits (B,), attention of the last step over the window (B, T) or None)."""
        h, _ = self.gru(x)
        h = self.norm_in(h)
        t = h.shape[1]
        causal = torch.triu(torch.ones(t, t, dtype=torch.bool, device=h.device), diagonal=1)
        a, w = self.attn(
            h, h, h, attn_mask=causal, need_weights=return_attention, average_attn_weights=True
        )
        h = self.norm_out(h + a)
        logits = self.head(h[:, -1]).squeeze(-1)
        return logits, (w[:, -1, :] if w is not None else None)


def hyperparameters(model: CausalAttentionGRU) -> dict:
    return {
        "n_features": model.gru.input_size,
        "hidden": model.gru.hidden_size,
        "layers": model.gru.num_layers,
        "heads": model.attn.num_heads,
        "dropout": float(model.attn.dropout),
    }
