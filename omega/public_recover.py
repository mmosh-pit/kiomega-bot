"""Pinned memory-transfer recovery, scoped to one public chat's directory."""
import os
from pathlib import Path
import sys

from config import init_config
from memory_export import create_memory_store
from memory_portability import MemoryTransfer

init_config(sys.argv[1:])
MemoryTransfer(transfer_dir=str(Path(os.environ['CHROMA_DB_PATH']).parent / 'transfers'),
               store=create_memory_store()).recover()
