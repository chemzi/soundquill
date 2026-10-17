import React from 'react';
import {useSourceLocatorLabel,useSourceReferenceLabel} from './SourceReferenceText.js';
export default function CitationButton({citation,seek}){
 const explicit=Object.hasOwn(citation,'source_locator'),locator=explicit?citation.source_locator:citation;
 const label=useSourceLocatorLabel(),text=useSourceReferenceLabel(),timed=(!explicit||!!locator?.segment_id)&&Number.isFinite(locator?.start)&&locator.start>=0;
 const target=timed?locator.start:locator?.segment_id;
 return React.createElement('button',{className:'citation',title:text(citation.quote),disabled:target==null,onClick:()=>seek(target)},label(citation));
}
