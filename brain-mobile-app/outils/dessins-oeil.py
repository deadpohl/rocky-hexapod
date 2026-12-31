# Les dessins du robot et leurs images, pour vérifier que l'app dessine le même œil.
# À lancer depuis un clone de la branche full-test : python dessins-oeil.py CHEMIN/src/test/resources/oeil
import sys,types,json,struct,io,os
import numpy as np
from PIL import Image
sys.path[:0]=['robot/display','robot','sim']
from extended import eye_process as e
out=[]
class Dev(e.GC9A01):
    def _send(self,img): out.append((json.dumps(e._drawn,separators=(',',':')),img.copy())); e._drawn.clear()
f=types.ModuleType('gc9a01'); f.GC9A01,f.WIDTH,f.HEIGHT=Dev,240,240; sys.modules['gc9a01']=f
import skins; from behaviors import HalBehavior
skins.read_emote=lambda:None
e.watch(skins._TwinEyesRenderer)
T=sys.argv[1]
for x in ['neutral','happy','surprised','curious','amazed','focused','puzzled','sad','impatient','wink','wary','tender','closed','dj','thinking','frown']:
    out.clear(); eye=skins._TwinEyesRenderer(Dev()); b=HalBehavior(eye); eye.beh=b; b.set_standing(True)
    if x=='frown': skins.read_emote=lambda:'defensive_aggressive'
    for i in range(60):
        b.set_rocky('thinking' if x=='thinking' else 'standby',look='ahead',expr=x if x in skins._TwinEyesRenderer.EXPRESSIONS or x=='surprised' else None); b.update(1/20); eye.render(i/20)
    j,img=out[-1]; open(f'{T}/{x}.json','w').write(j); Image.fromarray(img).save(f'{T}/{x}.png')
