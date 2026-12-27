"""Run by the user only for the chosen Firefox installation."""
from pathlib import Path
import json
folder=Path.home()/'.mozilla/native-messaging-hosts'
folder.mkdir(parents=True,exist_ok=True)
host=Path(__file__).resolve().with_name('host.py')
target=folder/'luna.astra.json'
with target.open('x') as out:
    json.dump(dict(name='luna.astra',description='Luna Astra local tab bridge',type='stdio',
                   path=str(host),allowed_extensions=['astra@luna.local']),out)
