"""Incremental JSON-token quarantine before an unvalidated draft is emitted.

Complete string tokens are checked in decoded form, including escaped credentials.
Unfinished strings/atoms stay private; raw key-fragment prefixes stay in holdback.
This checks credentials, not analysis structure or citations.
"""
import json

class DraftGuard:
    def __init__(self,key,check,emit,invalid):
        self.check,self.emit,self.invalid=check,emit,invalid
        self.token=[];self.mode=None;self.escaped=False;self.held=''
        n=min(8,len(key))
        fragments={key[i:i+n] for i in range(len(key)-n+1)} if n else set()
        self.prefixes={f[:i] for f in fragments for i in range(1,len(f))}
        self.max_hold=max(0,n-1)
    def feed(self,value):
        # Check the received fragment before emitting any part of this SSE event.
        self.check(value);ready=[]
        def finish_token():
            raw=''.join(self.token)
            if self.mode=='string':
                try:json.loads(raw).encode('utf-8')
                except (ValueError,UnicodeError):raise self.invalid()
            self.check(raw);ready.append(raw);self.token=[];self.mode=None
        for c in value:
            if self.mode=='string':
                self.token.append(c)
                if self.escaped:self.escaped=False
                elif c=='\\':self.escaped=True
                elif c=='"':finish_token()
                continue
            if self.mode=='atom':
                if c not in '{}[],: \r\n\t':self.token.append(c);continue
                finish_token()
            if c=='"':self.token=[c];self.mode='string';self.escaped=False
            elif c in '{}[],: \r\n\t':ready.append(c)
            else:self.token=[c];self.mode='atom'
        candidate=self.held+''.join(ready);self.check(candidate)
        hold=0
        for length in range(1,min(self.max_hold,len(candidate))+1):
            if candidate[-length:] in self.prefixes:hold=length
        self.held=candidate[-hold:] if hold else ''
        safe=candidate[:-hold] if hold else candidate
        if safe:self.emit(safe)
    def finish(self):
        # Called only after full JSON parses and passes credential checks.
        if self.mode=='string':raise self.invalid()
        tail=self.held+''.join(self.token);self.check(tail)
        self.held='';self.token=[];self.mode=None
        if tail:self.emit(tail)
