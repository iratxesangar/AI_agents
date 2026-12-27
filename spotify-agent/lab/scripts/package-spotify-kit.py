from pathlib import Path
import zipfile
root=Path(__file__).resolve().parent.parent
source=root/'starter'/'spotify-agent'
files=['collect.py','recommender.py','test_agent.py','test_access.py','criteria.example.json','README.md','.gitignore']
with zipfile.ZipFile(root/'public'/'spotify-agent-starter.zip','w',zipfile.ZIP_DEFLATED) as archive:
 for name in files: archive.write(source/name,arcname='spotify-agent/'+name)
print('Packaged Spotify Agent Python kit.')
