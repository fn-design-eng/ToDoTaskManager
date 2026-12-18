"use strict";

if (window.chrome?.webview) {
  const host = window.chrome.webview;
  const pending = new Map();
  const events = new Map();
  let nextId = 0;
  const send = (action, payload = '', callback) => {
    const id = callback ? String(++nextId) : '';
    if (callback) pending.set(id, callback);
    host.postMessage(id + '\n' + action + '\n' + payload);
  };
  const event = (name, convert = value => value) => ({
    connect: callback => events.set(name, value => callback(convert(value))),
  });
  host.addEventListener('message', ({data}) => {
    if (typeof data !== 'string') return;
    const separator = data.indexOf('\n');
    if (separator < 0) return;
    const key = data.slice(0, separator);
    const value = data.slice(separator + 1);
    if (pending.has(key)) {
      const callback = pending.get(key);
      pending.delete(key);
      callback(value);
    } else {
      events.get(key)?.(value);
    }
  });
  window.ttmDesktop = {
    initialize: callback => send('initialize', '', callback),
    chooseFile: callback => send('chooseFile', '', callback),
    chooseFolder: callback => send('chooseFolder', '', callback),
    chooseDatabase: (action, callback, path) => send('chooseDatabase', action + '\n' + path, callback),
    openTaskDetail: (id, path) => send('openTaskDetail', encodeURIComponent(id) + '\n' + path),
    loadFailed: () => send('loadFailed'),
    getCommentDraft: callback => send('getCommentDraft', '', callback),
    finishDetailClose: comment => send('finishDetailClose', comment),
    finishTaskDelete: (result, comment) => send('finishTaskDelete', result + '\n' + comment),
    fitInitialWidth: (width, callback) => send('fitInitialWidth', width, callback),
    fitInitialHeight: (height, callback) => send('fitInitialHeight', height, callback),
    fitDetailHeight: (height, callback) => send('fitDetailHeight', height, callback),
    filesDropped: event('filesDropped', value => {
      const fields = value.split('\n');
      const files = [];
      for (let i = 0; i + 1 < fields.length; i += 2) {
        if (fields[i + 1]) files.push({kind: fields[i], target: fields[i + 1]});
      }
      return JSON.stringify(files);
    }),
    closeRequested: event('closeRequested'),
    detailClosed: event('detailClosed'),
    quickTaskAdded: event('quickTaskAdded'),
    dropFiles(files) {
      if (!host.postMessageWithAdditionalObjects) return false;
      host.postMessageWithAdditionalObjects('\ndropFiles\n', files);
      return true;
    },
  };
}
