import {useSyncExternalStore} from 'react';
import {getLocale, subscribe} from './index.js';

export const useLocale = () => useSyncExternalStore(subscribe, getLocale, getLocale);
