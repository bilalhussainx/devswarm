"""Re-export EventEmitter from its canonical location in utils.streaming.

This module exists so that ``from agents.event_emitter import EventEmitter``
continues to work throughout the codebase.
"""

from utils.streaming import EventEmitter

__all__ = ["EventEmitter"]
