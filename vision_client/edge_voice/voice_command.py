"""One word per trigger, four coordinates + confirmation. No board mutation."""
from dataset_store import FILES,RANKS
class VoiceCommand:
    def __init__(self,min_confidence=.8):self.words=[];self.min_confidence=min_confidence
    def feed(self,label,confidence=1.0):
        if confidence<self.min_confidence or label=='desconocido':return 'repetir',None
        if label=='ruido':return 'silencio',None
        if label=='cancelar':self.words=[];return 'cancelada',None
        if label=='confirmar':
            if len(self.words)!=4:return 'faltan coordenadas',None
            move=''.join(self.words);self.words=[]
            if move[:2]==move[2:]:return 'origen igual al destino',None
            return 'propuesta',move
        if len(self.words)==4:return 'confirma o cancela',None
        if len(self.words)%2==0 and label in FILES:self.words.append('abcdefgh'[FILES.index(label)])
        elif len(self.words)%2==1 and label in RANKS:self.words.append(str(RANKS.index(label)+1))
        else:return 'palabra inesperada',None
        return 'parcial '+''.join(self.words),None
