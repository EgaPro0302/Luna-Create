"""Stream a final text answer. Only visible content may leave this module."""
import json
from time import perf_counter
from .metrics import current
from .output_filter import VisibleText
from .thinking import Plan


def stream(client,model,messages,used,plan,output,options,documents,emit,progress,cancelled):
    """Retry only a *finished, empty* thinking response. Never replay a tool."""
    for retry in (False,True):
        if cancelled():
            return
        if retry:
            if not plan.budget:
                break
            progress('','Пробую прямой ответ')
            plan=Plan(plan.mode,plan.task)
        control=plan.controls(model)
        # On the pinned llama.cpp build GBNF also constrains the hidden channel.
        # A word grammar can end a thinking turn before there is visible text.
        sampling={k:v for k,v in options.items() if not (plan.budget and k in ('grammar','temperature'))}
        payload=dict(model=model,messages=messages,stream=True,seed=42,max_tokens=output+plan.extra,
                     temperature=.15 if documents else .25,stream_options={'include_usage':True},**control)
        payload.update(sampling)
        trace=current.get()
        if trace:
            trace.begin_call(model,'answer',None if retry else used,client,messages,template_options=control)
            row=trace.inference[-1]
            plan.annotate(row)
            row.update(reply_budget=output,total_budget=payload['max_tokens'],empty_retry=retry)
        progress('', 'Обдумываю ответ' if plan.budget else 'Генерация ответа')
        complete,started=_read(client,payload,trace,emit,progress,cancelled)
        if cancelled():
            return
        if not complete:
            raise RuntimeError('Модель прервала ответ. Повторите запрос.')
        if started:
            return
        if trace:
            row['state']='empty'
    raise ValueError('Модель не вернула текст ответа. Попробуй сократить вопрос.')


def _read(client,payload,trace,emit,progress,cancelled):
    visible=VisibleText()
    complete=started=False
    usage_packet={}
    with client.stream('POST','/v1/chat/completions',json=payload) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if cancelled() or line.strip()=='data: [DONE]':
                break
            if not line.startswith('data:'):
                continue
            if trace:
                trace.event('first_sse')
                if trace.first_http is None:
                    trace.first_http=perf_counter()-trace.start
            packet=json.loads(line[5:])
            for key in ('timings','usage'):
                if packet.get(key):
                    usage_packet[key]=packet[key]
            if not packet.get('choices'):
                if packet.get('usage'):
                    continue
                raise ValueError('Неполный ответ локальной модели.')
            choice=packet['choices'][0]
            delta=choice.get('delta')
            if not isinstance(delta,dict) or delta.get('tool_calls') or delta.get('function_call'):
                raise ValueError('Модель предложила неподдерживаемое действие.')
            if trace and (delta.get('reasoning_content') or delta.get('reasoning')):
                trace.event('first_reasoning')
                trace.inference[-1]['reasoning_chunks']+=1
                trace.inference[-1]['thinking_observed']=True
            piece=visible.feed(delta.get('content') or '')
            if piece and (started or piece.strip()):
                if not started:
                    started=True
                    if payload.get('reasoning_budget_tokens'):
                        progress('', 'Генерация ответа')
                        piece=piece.lstrip('\r\n')
                if trace and piece.strip():
                    trace.event('useful')
                    trace.token()
                emit(piece)
            if reason:=choice.get('finish_reason'):
                if reason not in ('stop','length'):
                    raise ValueError('Модель не завершила ответ.')
                complete=True
                if reason=='length' and started:
                    emit('\n\n[Достигнут лимит ответа]')
    if trace:
        trace.record(payload['model'],usage_packet)
        if cancelled():
            trace.inference[-1]['state']='cancelled'
    if not cancelled():
        visible.finish()
    return complete,started
