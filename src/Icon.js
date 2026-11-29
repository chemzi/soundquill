import {createElement as h} from 'react';

export default function Icon({name,className}){
 return h('svg',{className:className?`i ${className}`:'i','aria-hidden':true},h('use',{href:`#i-${name}`}));
}
