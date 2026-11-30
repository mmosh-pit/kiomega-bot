"""Build-time patch: Omega v0.1.23 reads its prompt, history and Chroma paths
from each job's own settings instead of one fixed folder.

From kiomega-bot's public_runner (Elias, 28 Nov 2026), as kept in the Hive Mind
Omega kit. Fails the image build if the pinned Omega source has drifted.
"""
from pathlib import Path

ROOT = Path('/PeTTa/repos/Omega')


def scope_native_memory():
    replacements = {
        ROOT / 'src/memory.metta': [
            ('(library Omega (py-str ("./memory/prompt_" $provider ".txt")))',
             '(let $name (py-str ("prompt_" $provider ".txt")) (py-call (helper.kiduna_memory_file $name)))', 1),
            ('(library Omega ./memory/prompt.txt)', '(py-call (helper.kiduna_memory_file "prompt.txt"))', 1),
            ('(library Omega ./memory/history.metta)', '(py-call (helper.kiduna_memory_file "history.metta"))', 2),
        ],
        ROOT.parent / 'petta_lib_chromadb/lib_chromadb.py': [
            ('import uuid\nimport chromadb', 'import uuid\nimport os\nimport chromadb', 1),
            ('chromadb.PersistentClient(path="./chroma_db")',
             'chromadb.PersistentClient(path=os.environ.get("CHROMA_DB_PATH", "./chroma_db"))', 1),
        ],
        ROOT / 'src/helper.py': [
            ('    filename = "repos/Omega/memory/history.metta"',
             '    filename = kiduna_memory_file("history.metta")', 1),
        ],
    }
    for path, items in replacements.items():
        data = path.read_text()
        for old, new, expected in items:
            if old not in data and new in data:
                continue
            if data.count(old) != expected:
                raise RuntimeError(f'Pinned Omega memory code changed in {path}; refusing to build')
            data = data.replace(old, new)
        if path == ROOT / 'src/helper.py' and 'def kiduna_memory_file(' not in data:
            data += ('\n\ndef kiduna_memory_file(name):\n'
                     '    from config import config_get_by_key\n'
                     '    from pathlib import Path\n'
                     '    return str(Path(config_get_by_key("memoryDirectory", "repos/Omega/memory")) / name)\n')
        path.write_text(data)


if __name__ == '__main__':
    scope_native_memory()
    print('Omega memory paths now follow each job')
