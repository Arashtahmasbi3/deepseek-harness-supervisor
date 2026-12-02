"""Supervisor: a small, dependency-free watchdog that drives DeepSeek Harness
one step at a time and lets a local Ollama model audit each step.

Design rules (deliberate):
  * The control plane is code, never a model.
  * Precision comes from machine checks first, model judgement second.
  * The judge may only return a verdict; it can never rewrite the plan.
"""

__version__ = "0.1.0"
