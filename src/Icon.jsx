import React from 'react';
const assets=import.meta.glob('./assets/icons/*.svg',{eager:true,query:'?url',import:'default'});
export default function Icon({name,className=''}){
 const src=assets[`./assets/icons/ic_fluent_${name}_20_regular.svg`];
 return src?<span className={`icon ${className}`} style={{'--icon-image':`url("${src}")`}} aria-hidden="true"/>:null;
}
