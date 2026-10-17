import React,{createContext,useContext,useMemo} from 'react';
import {buildSourceReferenceIndex,sourceLocatorLabel,sourceReferenceText} from './source-reference-labels.js';
const ReferenceContext=createContext(new Map());
export function SourceReferencesProvider({segments,children}){
 const index=useMemo(()=>buildSourceReferenceIndex(segments),[segments]);
 return React.createElement(ReferenceContext.Provider,{value:index},children);
}
export function useSourceReferenceLabel(){
 const index=useContext(ReferenceContext);
 return value=>sourceReferenceText(value,index);
}
export function useSourceLocatorLabel(){
 const index=useContext(ReferenceContext);
 return value=>sourceLocatorLabel(value,index);
}
export default function SourceReferenceText({text}){
 const label=useSourceReferenceLabel();
 return label(text);
}
