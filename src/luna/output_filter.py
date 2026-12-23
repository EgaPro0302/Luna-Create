"""Withhold incomplete reasoning tags across SSE chunks, including cancellation."""
import re


class VisibleText:
    def __init__(self):
        self.pending = ''
        self.depth = 0

    def feed(self,part):
        self.pending += part
        visible = []
        while self.pending:
            pos = self.pending.find('<')
            if pos<0:
                if not self.depth:
                    visible.append(self.pending)
                self.pending = ''
                break
            if not self.depth:
                visible.append(self.pending[:pos])
            self.pending = self.pending[pos:]
            match = re.match(r'<(/?)(?:think|reasoning|analysis)>',self.pending,re.I)
            if match:
                self.depth = max(0,self.depth-1) if match[1] else self.depth+1
                self.pending = self.pending[match.end():]
            elif any(tag.startswith(self.pending.lower()) for tag in (
                    '<think>','</think>','<analysis>','</analysis>','<reasoning>','</reasoning>')):
                break
            else:
                if not self.depth:
                    visible.append('<')
                self.pending = self.pending[1:]
        return ''.join(visible)

    def finish(self):
        if self.pending or self.depth:
            raise ValueError('Неполный ответ локальной модели.')
