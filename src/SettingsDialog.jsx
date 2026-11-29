import React, {useEffect, useRef, useState} from 'react';
import ApiSettings from './ApiSettings.jsx';
import Icon from './Icon.js';
import {t} from './i18n/index.js';

export default function SettingsDialog({request, onClose, children}) {
  const dialog = useRef(null);
  const keepEditing = useRef(null);
  const [keyDirty, setKeyDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    const node = dialog.current;
    node.showModal();
    node.querySelector('input[name="base_url"]')?.focus();
    return () => node.close();
  }, []);
  useEffect(() => {
    if (confirming) keepEditing.current?.focus();
  }, [confirming]);
  function requestClose() {
    if (busy) return;
    if (keyDirty) setConfirming(true);
    else onClose();
  }
  return <dialog ref={dialog} className="settings-modal" aria-labelledby="settings-title"
    onCancel={event => {
      event.preventDefault();
      if (confirming) setConfirming(false);
      else requestClose();
    }}
    onClick={event => { if (event.target === dialog.current && !confirming) requestClose(); }}>
    <header>
      <h2 id="settings-title">{t('settings.title')}</h2>
      <button type="button" className="icon-btn" aria-label={t('common.close')} onClick={requestClose}><Icon name="x"/></button>
    </header>
    <ApiSettings request={request} onClose={requestClose} onKeyDirtyChange={setKeyDirty} onBusyChange={setBusy}>
      {children}
    </ApiSettings>
    {confirming && <div className="settings-discard" role="alert">
      <strong>{t('settings.unsavedTitle')}</strong>
      <p>{t('settings.unsavedBody')}</p>
      <button type="button" className="btn" ref={keepEditing} onClick={() => setConfirming(false)}>{t('settings.keepEditing')}</button>
      <button type="button" className="btn btn-danger" onClick={onClose}>{t('settings.discard')}</button>
    </div>}
  </dialog>;
}
