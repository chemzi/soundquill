# Audio proxy pilot 001

Baseline: R9 ae72d103803a40296d23ebb1bcb95057dd54bcbf. The first audio stream remains the selected stream. Use its absolute stream index and a positive integer stream bit_rate, never format.bit_rate. Threshold means decimal 320000 bits per second and refers to the complete audio stream average, not instantaneous peaks.

The existing ASR preparation, policy source hash, PCM, receipt and checkpoint descriptor stay byte-compatible. A separate controller starts only after input integrity preparation and never gates GPU acquisition or ASR. At most one proxy conversion runs, through the existing external-process boundary with its own process handle, cancellation event, generation and status JSON. It cannot change the main job stage/state/error/exports.

Known rates at or below the threshold reuse the existing track without encoding. Unknown rates retain the original track. Known high rates require an independently generated AAC proxy; stream copy cannot reduce bitrate. The output is published only after a complete decode, duration/rate/source/output validation and an atomic receipt. Interrupted/obsolete generations and partial files cannot become ready or cache hits.

Validated recovered media is used when the baseline integrity policy requires it; no global edit-list override is introduced. The audio-only proxy does not replace /media or the video player. Its independent status is exposed with the job and shown without estimated percentages. UI polling continues while this status is active after ASR ends.

Service shutdown and job cancellation stop the controller's owned process without discovering user processes. Resume keeps ASR and valid proxy artifacts, ignores partial proxy work, and prevents an older generation from publishing state over a newer one.

The team, boundary cases, official context-setting investigation, immutable baseline package and staged acceptance record are maintained in docs/pilot/001-audio-proxy.txt. This pilot has one engineering owner; review roles do not edit source concurrently.
