// Bind the iframe HTML cache key to the served build, without altering source identity.
export function readerAssetUrl(commit){
 return typeof commit==='string'&&/^[a-f0-9]{40}$/i.test(commit)?'./reader.html?build='+commit.toLowerCase():'./reader.html';
}
