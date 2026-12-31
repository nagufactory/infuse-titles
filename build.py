"""Build the macOS droplet from the shared CLI source."""
import os
import subprocess
from pathlib import Path
import shutil, plistlib

os.chdir(Path(__file__).resolve().parent)
bundle = Path('build/Infuse Titles.app')
if bundle.exists():
    shutil.rmtree(bundle)
bundle.parent.mkdir(exist_ok=True)
subprocess.run(['osacompile', '-s', '-o', bundle, 'editor.applescript'], check=True)
app = bundle / 'Contents'
shutil.copyfile('infuse_title.py',app/'Resources/infuse_title.py')
plugin = app/'PlugIns/InfuseProgress.bundle'
helper = plugin/'Contents/MacOS/InfuseProgress'
helper.parent.mkdir(parents=True)
(plugin/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(
    CFBundleIdentifier='local.mp4.infusetitles.progress', CFBundlePackageType='BNDL',
    CFBundleExecutable='InfuseProgress', NSPrincipalClass='InfuseProgressController')))
subprocess.run(['swiftc','-O','-parse-as-library','-Xlinker','-bundle','Progress.swift','-o',helper],check=True)
subprocess.run(['codesign','--force','--sign','-',plugin],check=True)
p=app/'Info.plist'
d=plistlib.loads(p.read_bytes())
for k in list(d):
    if k.startswith('NS') and k.endswith('UsageDescription'): del d[k]
d.update(CFBundleIdentifier='local.mp4.infusetitles',CFBundleVersion='21',CFBundleShortVersionString='3.18',CFBundleDevelopmentRegion='ja',CFBundleDocumentTypes=[dict(CFBundleTypeExtensions=['mp4','m4v'],CFBundleTypeRole='Viewer',LSHandlerRank='Alternate',LSItemContentTypes=['public.mpeg-4','com.apple.m4v-video'])])
p.write_bytes(plistlib.dumps(d))
subprocess.run(['codesign', '--force', '--sign', '-', bundle], check=True)
subprocess.run(['codesign', '--verify', '--deep', '--strict', bundle], check=True)
print(bundle.resolve())
