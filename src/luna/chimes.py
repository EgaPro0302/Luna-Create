"""Generate an original alternative for installations without the local soundtrack."""
import wave
from pathlib import Path


def synthesize(name):
    import numpy as np
    length = 6.28 if name=='rise' else 3.5
    t = np.arange(round(length*48000))/48000
    stereo = np.zeros((len(t),2))
    cues = ([(0,196,3.8),(.42,293.66,3),(.95,440,2.4),(1.6,587.33,2.6),
             (2.31,1174.66,1.35),(2.65,1479.98,1.7),(2.85,392,3.4)]
            if name=='rise' else [(0,392,2.8),(.33,587.33,2.2),(.8,293.66,2.7)])
    for i,(start,hz,duration) in enumerate(cues):
        x=np.clip((t-start)/duration,0,1)
        level=.065 if hz<1000 else .024
        tone=level*np.sin(np.pi*x)**2*np.sin(2*np.pi*hz*(t-start)+.3*np.sin(9*t))
        pan=.5+.36*np.cos(i+np.pi*x)
        stereo[:,0]+=tone*pan
        stereo[:,1]+=tone*(1-pan)
    return (stereo*32767).astype('<i2').tobytes()


if __name__=='__main__':
    folder=Path(__file__).resolve().parents[2]/'assets'/'audio'
    folder.mkdir(exist_ok=True)
    for name in ('rise','glide'):
        file=folder/(name+'.wav')
        if not file.exists():
            with file.open('xb') as raw,wave.open(raw,'wb') as sound:
                sound.setparams((2,2,48000,0,'NONE','not compressed'))
                sound.writeframes(synthesize(name))
