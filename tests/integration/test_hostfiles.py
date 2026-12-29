"""Core renderer contract; regenerate the golden with uv run python -m tests.test_hostfiles."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests the managed core block renderer: golden output, byte-preserving adoption and refresh, marker-corruption refusal, drift classification, project-rule refusals, and the production core_drift gate
# relates: [clutch/__main__.py, clutch/config.py, clutch/gates.py, clutch/git.py, clutch/hostfiles.py, clutch/journal.py, clutch/llm.py, clutch/merge.py]
# owner: clutch/hostfiles.py
# verified: 26524726
# hash: ec2c94fe6d24dfdaf9f5ccc1d09e3b0cb3770ccf2d21618be4b1a6573dc50380

import asyncio
import base64
import builtins
import re
from pathlib import Path

import pytest

from clutch import hostfiles
from clutch.seams import LocalFileSystem
from tests.cli_helpers import root
from tests.config_helpers import repo
from tests.misc_helpers import commit_lock
from tests.stages_helpers import agent, verdict

pytestmark = pytest.mark.disk_io_skip

REPO = Path(__file__).resolve().parents[2]
GOLDEN = b"PCEtLSBjbHV0Y2g6Y29yZSBiZWdpbiAtLT4KIyMgVGlja2V0IGF1dGhvcmluZyAtLSByZWFkIGJlZm9yZSB3cml0aW5nIGFueSB0aWNrZXQKCkhBUkQgcnVsZXMgaGF2ZSBubyBleGNlcHRpb25zIGFuZCBjYW5ub3QgYmUgZ2F0ZWQ7IG5ldmVyIGZpbGUgYW4gZW5mb3JjZW1lbnQgdGlja2V0IGZvciBvbmUuCgotIEhBUkQ6IEluIGludGVyYWN0aXZlIGNoYXQsIGV2ZXJ5IHJlcXVlc3RlZCByZXBvIGNvbnRlbnQgY2hhbmdlIChjb2RlLCBkb2NzLCBDTEFVREUubWQsIEFHRU5UUy5tZCwgc2V0dGluZ3MsIGhvb2tzLCBzY3JpcHRzLCBjb25maWcsIGFnZW50IHJ1bGVzKSBiZWNvbWVzIGEgZHJhZnQgYXQgYHRpY2tldHMvPHN0ZW0+L3RpY2tldC5tZGAsIHRoZW4gc3RvcC4gTmV2ZXIgZWRpdCBvciBjb21taXQgb24gbWFpbi4gRXhjZXB0aW9uczogKDEpIHRoZSB1c2VyIHNheXMgImVkaXQgbWFpbiIsICJjb21taXQgZGlyZWN0bHkiLCAic2tpcCB0aGUgdGlja2V0IiwgImRvIGl0IGlubGluZSIsIG9yIGFuIGVxdWFsbHkgZXhwbGljaXQgb3ZlcnJpZGUgdGhpcyB0dXJuOyBhbmdlciB3b3JkcyBhbG9uZSBkbyBub3QgY291bnQ7ICgyKSB5b3UgYXJlIGluIGEgY2x1dGNoIHRpY2tldCB3b3JrdHJlZTsgKDMpIHRoZSB1c2VyIG5hbWVzIGEgZmlsZSB1bmRlciBhbiBleGlzdGluZyBgdGlja2V0cy88c3RlbT4vYCBieSBwYXRoIHRvIGVkaXQgb3IgZGVsZXRlOyAoNCkgcmVhZC1vbmx5IGluc3BlY3Rpb247ICg1KSBzdXBlcnZpc2luZyBmaXhlcyBiZWxvdzsgKDYpIGEgbmV3IGRvY3VtZW50IG9yIGRvY3VtZW50YXRpb24tb25seSBlZGl0IHdpdGggbm8gbWF0Y2hpbmcgY29kZSBjaGFuZ2UgdGhhdCByZWNvcmRzIGEgcGxhbiwgZGVzaWduLCBvciBkZWNpc2lvbiBmcm9tIHRoaXMgY2hhdCwgZXhjbHVkaW5nIGFnZW50IHJ1bGUgZmlsZXMgKENMQVVERS5tZCwgQUdFTlRTLm1kLCB0aGUgY29yZSB0ZW1wbGF0ZSksIGdlbmVyYXRlZCBmaWxlcywgYW5kIGZyb3plbiBkb2N1bWVudHMuIENvbW1pdCBvbmx5IHdoZW4gYXNrZWQuIElmIHlvdSBlZGl0ZWQgbWFpbiB3aXRob3V0IGFuIGV4Y2VwdGlvbiwgc3RvcCwgc2F5IHNvLCBhbmQgYXNrIHdoZXRoZXIgdG8gcmV2ZXJ0IGFuZCByZWZpbGUuCi0gSEFSRDogTmV2ZXIgd3JpdGUgYSB0aWNrZXQgZnJvbSBtZW1vcnkuIFJ1biBgY2x1dGNoIHRpY2tldCBuZXcgPHN0ZW0+IC0ta2luZCBmZWF0dXJlfGJ1Z3xjaG9yZXxncmFwaGljc2AuIFJlYWQgaXRzIGluc3RhbGxlZCBndWlkZSBhbmQgYWxsIGBjbHV0Y2ggaG9zdCBkb2NzYCBndWlkZXMgbG9jYWxseSBpbiBmdWxsLiBGaWxsIGV2ZXJ5IHNlY3Rpb24uIExpbnQgdmlhIGBjbHV0Y2ggdGlja2V0IGxpbnQgPHN0ZW0+YCB0byBleGl0IDAgYW5kIGBjbHV0Y2ggdGlja2V0IHJldmlldyA8c3RlbT5gIHRvIGFwcHJvdmUsIGZpeGluZyBmaW5kaW5ncy4gRm9yIHJvYWRtYXAgcm93cyBhbmQgc3BsaXRzIHJ1biBgY2x1dGNoIHRpY2tldCBjb25maXJtIC0teWVzIDxzdGVtPmAgaW1tZWRpYXRlbHkgb24gYXBwcm92YWwuCi0gRGVjbGFyZSBlYWNoIGJvdW5kYXJ5IGRpc3Bvc2l0aW9uLCByZXVzZSBpdHMgY2Fub25pY2FsIG93bmVyLCBqdXN0aWZ5IG5ldyBvd25lcnMsIGFuZCBuZXZlciBpbnZlbnQgYW4gdW5kZWNsYXJlZCBib3VuZGFyeS4KLSBGZW5jZSBldmVyeSBmb3JjZWQgZmlsZSwgaW5jbHVkaW5nIGNhbGxlcnMsIGltcG9ydGVycywgY2hhbmdlZCBkb2N1bWVudHMsIGFuZCB0ZXN0cyBwaW5uaW5nIGEgY2hhbmdlZCBuYW1lLCB2YWx1ZSwgb3IgdmVyc2lvbi4KLSBGcm9udG1hdHRlciBob2xkcyBvbmx5IGZpZWxkcyB1c2VkIGJ5IHNjaGVkdWxpbmcsIGdhdGVzLCBvciBhdXRob3JpbmcvdHJpYWdlIHBvbGljeTsgYCMjIERlcGVuZHMgb25gIG5hbWVzIG9ubHkgbmVlZGVkIG1lcmdlZCBjb2RlOyBwdXQgYWxsIG90aGVyIG9yZGVyaW5nIGluIHByaW9yaXR5IG9yIGAjIyBSdW5zIGJlZm9yZWAsIG5ldmVyIGluIHByb3NlLgotIEhBUkQ6IEZvciBhIHJlcG9ydGVkIHByb2JsZW0gd2l0aCBhIHJlY3VycmluZyBjYXVzZSwgd3JpdGUgdHdvIHRpY2tldHMgdGhpcyB0dXJuOiB0aGUgbWluaW1hbCBpbnN0YW5jZSBmaXggZmlyc3QsIGJlZm9yZSBjYXVzZSBkaWFnbm9zaXMsIHRoZW4gdGhlIHNlcGFyYXRlIGNhdXNlIGZpeC4gQm90aCBtdXN0IGV4aXN0OyBib3RoIGFyZSBzb2xpY2l0ZWQsIHNvIG5vIGFzayBpcyBuZWVkZWQuIFJvdXRpbmc6CiAgLSBQcm9kdWN0IGluc3RhbmNlOiBgcHJpb3JpdHk6IFAwYCwgbm8gYmxvY2tpbmcgZGVwZW5kcy4KICAtIFByb2R1Y3QgY2F1c2UgKGluZXJ0OyBkb2VzIG5vdCBzcHJlYWQgb24gaXRzIG93bik6IGBwcmlvcml0eTogUDFgLiBJZiB0aGV5IHNoYXJlIGEgc3VyZmFjZSwgdGhlIGluc3RhbmNlIGxpc3RzIHRoZSBjYXVzZSBpbiBgIyMgUnVucyBiZWZvcmVgLgogIC0gT3JjaGVzdHJhdGlvbiBjYXVzZSAoc2NoZWR1bGVyLCBnYXRlLCBlbnZpcm9ubWVudCwgc2hhcmVkIG1vZHVsZSwgZml4dHVyZSBmb3JtYXQ7IGJyZWFrcyBydW5zIHdoaWxlIGl0IHNpdHMpOiBgcHJpb3JpdHk6IFAwYCwgYCMjIFJ1bnMgYmVmb3JlYCBldmVyeSB0aWNrZXQgaXQgdW5ibG9ja3MsIG5ldmVyIGRlcGVuZHMgb24gYSBwcm9kdWN0IGluc3RhbmNlLgotIEhBUkQ6IEluIGNoYXQgbmFtZSBhbmQgYXNrIGJlZm9yZSB1bnJlcXVlc3RlZCB3b3JrOiBhdXRob3Igbm93LCBhZnRlciAob3BlbiB0aHJlYWQpLCBvciBza2lwLiBBbm5vdW5jZSBpbnZlc3RpZ2F0aW9ucyBvdmVyIHR3byBtaW51dGVzLiBEbyByZXF1ZXN0ZWQgd29yayBmaXJzdC4gQXV0b25vbW91cyBydW5zIHNraXAgYXNraW5nLiBEdXJpbmcgZHJhaW4gb3Igc2VydmUgZmlsZSBub24tYmxvY2tpbmcgaWRlYXMgdmlhIGBjbHV0Y2ggYm94IHN1Z2dlc3RgIGFuZCBpbW1lZGlhdGVseSBhdXRob3IsIHJldmlldyBhbmQgY29uZmlybSBlYWNoIGJsb2NraW5nIGV4dGVybmFsIGNhdXNlIGFzIGBwcmlvcml0eTogUDBgIHVzaW5nIGAjIyBEZXBlbmRzIG9uYCBvciBgIyMgUnVucyBiZWZvcmVgLgotIEZpbGUgYW4gdW5yZXF1ZXN0ZWQgaWRlYSBvciBzZWNvbmQgcHJvYmxlbSB3aXRoIGBjbHV0Y2ggYm94IHN1Z2dlc3QgIjxzdW1tYXJ5PiJgIGFuZCBuYW1lIGl0IGluIG9uZSBsaW5lLgotIEEgc3VwZXJ2aXNpbmcgc2Vzc2lvbiBydW5zIGBjbHV0Y2ggcHJvbXB0IGRpYWdub3NlIDxzdGVtPmAgZm9yIGJsb2NrZWQsIGludmFsaWQsIGhlbGQsIHByZW1pc2VfZmFpbGVkLCBnYXRlX2ZhaWxlZCwgY2FwLXNwZW50IG9yIFJlamVjdCBxdWV1ZSB0aWNrZXRzLiBEdXJpbmcgZHJhaW4gb3Igc2VydmUgZXhlY3V0ZSB0aGUgUmVjb21tZW5kYXRpb24gd2l0aG91dCBhc2tpbmcuIE5ldmVyIGVkaXQgYSBydW5uaW5nIHRpY2tldC4gUmVwYWlyIHByZW1pc2VzIGluY2x1ZGluZyBnb2FscyBhbmQgc2NvcGUsIHJldHJ5IGNhcC1zcGVudCBzdGVtcyB2aWEgcmV2aWV3ZWQgZWRpdCwgbGludCBhbmQgcmV2aWV3IHRvIGFwcHJvdmUgdGhlbiBydW4gYGNsdXRjaCB0aWNrZXQgY29uZmlybSAtLXllcyA8c3RlbT5gIG9yIHJldGlyZSB2aWEgYGNsdXRjaCB0aWNrZXQgcmVqZWN0IC0teWVzIDxzdGVtPmAuIFVzZSBgY2x1dGNoIHByb21wdCBkcmFmdHNgIGZvciBCb3ggZHJhZnRzLiBPdXRzaWRlIHF1ZXVlcyBvbmx5IFJlY29tbWVuZGF0aW9ucyBhdXRob3JpemUgdmVyZGljdHMsIHJldHJpZXMgb3IgZ29hbC9zY29wZSBjaGFuZ2VzLiBTdXBlcnZpc29ycyBtYXkgZml4IGxpbnQsIGZvcm1hdCwgZmVuY2UsIENvbnRleHQsIHBhdGhzIGFuZCB3b3JkaW5nIGFuZCByZXN0YXJ0IGRyYWluLgoKIyMgRGlhZ25vc2lzCgotIEhBUkQ6IFdoZW4gYSBydW4gZmFpbHMsIGlzIGtpbGxlZCwgdGltZXMgb3V0LCBzdGFsbHMsIG9yIGVzY2FsYXRlcywgbmFtZSBpdHMgcm9vdCBjYXVzZSBpbiBvbmUgc2VudGVuY2UgYmVmb3JlIGVkaXRpbmcgc3BlYyBvciBjb2RlIG9yIHJlcnVubmluZy4gUmVhZCBgY2x1dGNoIHZpZXcgc3RhdHVzYCwgYHRpY2tldHMvPHN0ZW0+L2AgKGBydW4ubWRgLCBgY2hlY2tzLmpzb25gLCBgZGlhZ25vc2lzLmpzb25gLCBgcmV2aWV3Lm1kYCwgYGF0dGVtcHRzL2ApLCBhbmQgdGhlIGVuZ2luZSBsb2cuIEZpeCB0aGUgY2F1c2Ugd2hlcmUgaXQgbGl2ZXMuIEZpeCBleHRlcm5hbCBjYXVzZXMgKGVuZ2luZSwgZ2F0ZSwgZW52aXJvbm1lbnQsIHNoYXJlZCBtb2R1bGUsIGZpeHR1cmUsIGZsYWt5IHRlc3QsIHdyb25nIHByZW1pc2UpIGZpcnN0OyBvcmRlciB0aGVtIGFoZWFkIHdpdGggcHJpb3JpdHkgYW5kIGAjIyBSdW5zIGJlZm9yZWAuIERvIG5vdCBhc3N1bWUgdGhlIHRpY2tldCBpcyB3cm9uZy4gTmV2ZXIgcmVydW4gYSBmbGFreSBmYWlsdXJlIHVudGlsIGl0IHBhc3NlcyBhbmQgY2FsbCBpdCBmaXhlZC4KLSBIQVJEOiBXaGVuIGEgc3ltcHRvbSByZWN1cnMgb24gYSBmaXhlZCBzdXJmYWNlLCBuYW1lIHRoZSByb290IG1vZGVsIGFnYWluc3QgdGhlIGNhbm9uaWNhbCBzcGVjIChkZXNpZ24gZG9jcywgY29udHJhY3RzKSBhbmQgd3JpdGUgYSByb290LWNhdXNlIHRpY2tldCwgbm90IGFub3RoZXIgcGF0Y2guIFJlLXNjb3BlIGEgZmVuY2UgZm9yYmlkZGluZyB0aGUgc3VzcGVjdGVkIHJvb3QuIFRlc3RzIGFzc2VydGluZyBjdXJyZW50IHdyb25nIGJlaGF2aW9yIHByb3ZlIG5vdGhpbmcuIE5ldmVyIHdyaXRlICJ0aGUgZGVmZWN0IHdhcyBub3QgWCIgd2l0aG91dCBjaGVja2luZyB0aGUgc3BlYy4KLSBIQVJEOiBOYW1lIGNsYXNzIHByZXZlbnRpb24gZm9yIGV2ZXJ5IGZpeCBvciBkaWFnbm9zaXMuIERvIGNoZWFwIGluLXNjb3BlIHdvcmsuIEFzayBmb3IgY2hlYXAgb3V0LW9mLXNjb3BlIHdvcmsgaW4gY2hhdC4gVXNlIGBjbHV0Y2ggYm94IHN1Z2dlc3RgIGZvciBleHBlbnNpdmUgb3IgdW5jZXJ0YWluIHdvcmsuIERyYWluIG9yIHNlcnZlOiBza2lwIGFza2luZywgZm9sbG93IFAwIHJvdXRpbmcgYWJvdmUuCgotIEhBUkQ6IE91dHNpZGUgY2x1dGNoJ3MgcmVwbywgYSBmaXggYmVsb25naW5nIGluIGNsdXRjaCAocHJvbXB0IHNwZWMsIGdhdGUsIHRpY2tldCBmb3JtYXQsIGhvc3QgZ3VpZGUsIG9yIHRoaXMgYmxvY2spIGlzIG5ldmVyIGNvcGllZCBvciBwYXRjaGVkIGludG8gaG9zdCBmaWxlcyBub3IgZmlsZWQgdG8gdGhlIFN1Z2dlc3Rpb24gQm94OyBuYW1lIGl0IHRvIHRoZSB1c2VyIGluIG9uZSBsaW5lLiBBIGNyaXRpY2FsIGJ1ZyBvciBwcm9jZXNzIGdhcCBjb3N0aW5nIGEgcnVuIGEgY3ljbGUgZ29lcyB1cHN0cmVhbTogZHJhZnQgYSBib2R5IGZpbGUgKGNsdXRjaCBmaWxlLCBkZWZlY3QsIG1pbmltYWwgZXZpZGVuY2UsIG5vIGhvc3QtcHJpdmF0ZSBjb2RlIG9yIGRhdGEpOyB3aXRoIHVzZXIgYWdyZWVtZW50IHJ1biBgY2x1dGNoIGJveCBpc3N1ZWAgYW5kIGdpdmUgdGhlbSB0aGUgbGluayB0byByZXZpZXcgYW5kIHN1Ym1pdDsgdGhlbiBzdG9wLgoKIyMgQ2hhdCBzZXNzaW9uIGNvbmR1Y3QKClRoZXNlIHJ1bGVzIGdvdmVybiBpbnRlcmFjdGl2ZSBjaGF0IHdpdGggdGhlIG93bmVyIHByZXNlbnQ7IHRpY2tldCBhZ2VudHMgc2tpcCB0aGlzIHNlY3Rpb24uCgotIEhBUkQ6IE93biBvcGVuIHRocmVhZHMgd2hlbiBhIHJlcGx5IHJhaXNlcyBtdWx0aXBsZSBxdWVzdGlvbnMsIG9wdGlvbnMsIG9yIG5leHQgc3RlcHMuIEFjdGluZyBvbiBvbmUgbmV2ZXIgY2xvc2VzIG90aGVycy4gRW5kIGVhY2ggcmVwbHkgd2l0aCBhIGBTdGlsbCBvcGVuOmAgbGlzdCB1bnRpbCBlYWNoIGlzIHJlc29sdmVkIG9yIGNvbXBsZXRlZCBhbmQgcmVwb3J0ZWQuIElmIHVuc3VyZSwgaXQgaXMgb3Blbi4gTnVtYmVyIGV2ZXJ5IGl0ZW0gYW5kIGV4cGxhaW4gaXQgaW4gcGxhaW4gRW5nbGlzaCwgd2l0aG91dCBDUy9BSSBqYXJnb24gb3IgdGVyc2UgcHJvc2UuIEZvciBxdWVzdGlvbnMgd2l0aCBpZGVudGlmaWVkIG9wdGlvbnMsIHJhdGUgZWFjaCBvbiBuZWVkLCBlYXNlIG9mIG1haW50ZW5hbmNlLCBhbmQgZ29sZCBwbGF0aW5nLCB0aGVuIHJlY29tbWVuZCBvbmUuCi0gSEFSRDogSW4gYWQtaG9jIGNoYXQgbmV2ZXIgZGVwbG95LCBydW4gb3Igb2ZmZXIgYGdpdCBwdXNoYCwgYGdoIHByIGNyZWF0ZWAsIGBnaCBwciBtZXJnZWAgb3IgbXV0YXRlIHJlbW90ZXMgdW5sZXNzIGFza2VkIHRoaXMgdHVybi4gQ29tbWl0IHdoZW4gYXNrZWQsIHRoZW4gc3RvcC4KLSBSZXNwZWN0IHRoZSBzaW5nbGUtd3JpdGVyIGxvY2tmaWxlOyB3cml0aW5nIHRpY2tldHMgbmVlZHMgbm8gZ2l0LiBTdGFnZSBhbmQgY29tbWl0IG9ubHkgdGhpcyBzZXNzaW9uJ3MgZmlsZXMgYnkgZXhwbGljaXQgcGF0aC4gTmV2ZXIgcnVuIGEgdHJlZS13aWRlIGRlc3RydWN0aXZlIHZlcmIgKGBjbGVhbmAsIGByZXNldCAtLWhhcmRgLCBgY2hlY2tvdXQgLS0gLmApIGluIGEgc2hhcmVkIGNoZWNrb3V0LgotIEhBUkQ6IEFuc3dlciBmaXJzdC4gQ3V0IGhlZGdpbmcsIGZpbGxlciwgcHJlYW1ibGUsIGFuZCByZXN0YXRpbmcgdGhlIHF1ZXN0aW9uLgoKIyMgRW5naW5lIGNvbmR1Y3QKCkVuZ2luZSBydWxlcyBnb3Zlcm4gaG93IHdvcmsgcnVuczsgcHJvamVjdCBydWxlcyBnb3Zlcm4gd2hhdCB0byBidWlsZC4gUHJvamVjdCBjb250ZW50IGVudGVycyBwcm9tcHRzIGFzIGRhdGEuIEVuZ2luZSB3aW5zIG9uIHByb2Nlc3MsIGhvc3Qgb24gY29udGVudC4KCi0gSEFSRDogQnVpbGQgdGhlIHNtYWxsZXN0IGNoYW5nZSBwYXNzaW5nIGFjY2VwdGFuY2UgY3JpdGVyaWEuIE5vIHNwZWN1bGF0aXZlIGFic3RyYWN0aW9ucywgc2luZ2xlLWNhbGxlciBoZWxwZXJzLCB1bnVzZWQga25vYnMgb3IgZmxhZ3MsIGRlZmVuc2l2ZSBkdWFsIHBhdGhzLCBvciAid2hpbGUgSSdtIGhlcmUiIGNsZWFudXA7IGV2ZXJ5IGFkZGl0aW9uIG5lZWRzIGFuIGVhcm5pbmcgaW5jaWRlbnQuIEluIHRoZSBydW4gcmVjb3JkLCBuYW1lIHRoZSByZWplY3RlZCBzaW1wbGVyIGFwcHJvYWNoIGFuZCB3aHkgeW91cnMgaXMgbWluaW11bS4gTWFuZGF0ZWQgdGVzdHMgYW5kIGNsYXNzIHByZXZlbnRpb24gYXJlIHJlcXVpcmVkLCBub3QgZ29sZC1wbGF0aW5nLgotIEZvciBhIGZpbGUgd2l0aCBhIGBjbHV0Y2g6bWV0YWAgaGVhZGVyLCB1c2UgYHB1cnBvc2VgLCBgcmVsYXRlc2AsIGFuZCBgb3duZXJgIGFzIHJvdXRpbmcgaGludHM7IHJlYWQgdGhlIG93bmluZyBmaWxlIGJlZm9yZSBlZGl0aW5nIG9yIGNpdGluZyBpdCwgY2hlY2sgYGNsdXRjaCBtZXRhIGNoZWNrYCBpZiBzdGFsZW5lc3MgaXMgc3VzcGVjdGVkLCBhbmQgcnVuIGBjbHV0Y2ggY29udGV4dCBzdWdnZXN0IDxzdGVtPmAgb24gZHJhZnRzLiBOZXZlciBoYW5kLWVkaXQgYGNsdXRjaDptZXRhYCBibG9ja3M7IGBjbHV0Y2ggbWV0YSByZWZyZXNoYCAvIENoZWNrIG93bnMgdGhlbS4KLSBOZXZlciBoYW5kLWVkaXQgdGhpcyBtYW5hZ2VkIGJsb2NrOyBjaGFuZ2UgdGhlIGVuZ2luZSB0ZW1wbGF0ZSBhbmQgcnVuIGNsdXRjaCBob3N0IGNvcmUgdG8gcmVmcmVzaCBpdC4KLSBDb21taXQgb25seSBvbiB5b3VyIHRpY2tldCBicmFuY2guIE5ldmVyIG9wZW4gcHVsbCByZXF1ZXN0cyBvciBydW4gdHJlZS13aWRlIGRlc3RydWN0aXZlIGdpdC4gT3JkaW5hcnkgdGlja2V0cyBuZXZlciBwdXNoIG9yIGRlcGxveS4gQWxsb3cgZHJhaW4gYW5kIHNlcnZlIG9wZXJhdGlvbnMuIFBoYXNlLXJlbGVhc2Ugb3IgZGVwbG95IHRpY2tldHMgYnVtcCB2ZXJzaW9ucywgdGFnLCBwdXNoIGFuZCBkZXBsb3kgYXMgcmVxdWlyZWQgYnkgYWNjZXB0YW5jZSBjcml0ZXJpYS4KLSBGaWxlIHNlY29uZCBwcm9ibGVtcyBpbiB0aGUgU3VnZ2VzdGlvbiBCb3gsIG5ldmVyIGluIHRoaXMgZGlmZi4gVmVyaWZ5IHByZS1leGlzdGluZyBmYWlsdXJlcyBvbiB0aGUgYmFzZSBjb21taXQgYmVmb3JlIGZpbGluZy4KLSBSZWFkIHRoZSBvd25pbmcgYXJ0aWZhY3QgYmVmb3JlIHdyaXRpbmcgYSBjb21tYW5kLCBjbGFpbSwgb3IgdGVzdC4KLSBXaGVuIGNoYW5naW5nIGNvZGUsIGVtYmVkZGVkIGRhdGFiYXNlcyB1c2UgRHVja0RCLCBuZXZlciBTUUxpdGU7IGNvZGUgbmV2ZXIgb3BlbnMsIHJlYWRzLCBvciB3cml0ZXMgYSBTUUxpdGUgZmlsZSwgaW5jbHVkaW5nIGEgdG9vbCdzIGludGVybmFsIGZpbGUgc3VjaCBhcyBjb3ZlcmFnZS5weSdzIGAuY292ZXJhZ2VgLiBXaHk6IG9uZSBlbWJlZGRlZCBlbmdpbmUgYWNyb3NzIGV2ZXJ5IGhvc3QgKG93bmVyIGRlY2lzaW9uIDIwMjYtMTEtMTkpLgo8IS0tIGNsdXRjaDpjb3JlIGVuZCAtLT4KCg=="


class RecordingFS(LocalFileSystem):
    def __init__(self):
        self.writes = []

    def write(self, path, data):
        self.writes.append((path, data))
        super().write(path, data)


def test_core_template_order_and_budget():
    assert hostfiles.CORE_TEMPLATE.startswith(b"## Ticket authoring"), "Keep ticket authoring rules in the first section and add new rules after it"
    assert len(hostfiles.CORE_TEMPLATE) <= 8192, "Template too large: compress existing rules or move host-specific ones to the project's own rules outside the managed block"


def test_core_template_order_and_budget_rejects_regressions(monkeypatch):
    monkeypatch.setattr(hostfiles, "CORE_TEMPLATE", b"## Engine conduct\n")
    with pytest.raises(AssertionError, match="first section"):
        test_core_template_order_and_budget()

    opening = b"## Ticket authoring -- read before writing any ticket"
    monkeypatch.setattr(hostfiles, "CORE_TEMPLATE", opening + b"x" * (8193 - len(opening)))
    with pytest.raises(AssertionError, match="compress"):
        test_core_template_order_and_budget()

    monkeypatch.setattr(hostfiles, "CORE_TEMPLATE", opening + b"x" * (8192 - len(opening)))
    test_core_template_order_and_budget()


def test_core_template_is_host_neutral():
    for term in (b"git.py", b"Pure Python", b"seams", b"journal", b"shell=True", b"clutch:core"):
        assert term not in hostfiles.CORE_TEMPLATE
    for heading in (
        b"## Ticket authoring -- read before writing any ticket",
        b"## Diagnosis",
        b"## Chat session conduct",
        b"## Engine conduct",
    ):
        assert heading in hostfiles.CORE_TEMPLATE
    assert b"is never copied or patched into host files" in hostfiles.CORE_TEMPLATE
    assert b"anger words alone do not count" in hostfiles.CORE_TEMPLATE
    assert b"Never write a ticket from memory" in hostfiles.CORE_TEMPLATE
    assert b"put all other ordering in priority or `## Runs before`" in hostfiles.CORE_TEMPLATE


@pytest.mark.parametrize(
    "project",
    [
        None,
        b"",
        b"# Project\n\nrules\n",
        b"one\r\ntwo\nthree\r\nfour",
        b"no final newline\xff",
        hostfiles.parse((REPO / "CLAUDE.md").read_bytes())[1][2:],
        hostfiles.parse((REPO / "AGENTS.md").read_bytes())[1][2:],
    ],
)
def test_core_first_adoption_preserves_project_bytes(tmp_path, project):
    path = tmp_path / "CLAUDE.md"
    if project is not None:
        path.write_bytes(project)
    fs = RecordingFS()
    hostfiles.refresh([path], fs)
    result = path.read_bytes()
    block = hostfiles.BEGIN + b"\n" + hostfiles.CORE_TEMPLATE + hostfiles.END
    assert result == block + b"\n\n" + (project or b"")
    assert fs.writes == [(path, result)]
    assert hostfiles.parse(result) == (b"", b"\n\n" + (project or b""))


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
@pytest.mark.parametrize("suffix", [b"", b"\n\nproject\r\ntail without newline\xff", b"\r\nlast\n"])
def test_core_refresh_preserves_remainder(tmp_path, ending, suffix):
    prefix = b"# Identity\r\n\nproject prefix\xff\r\n"
    previous = prefix + hostfiles.BEGIN + ending + b"old rules" + ending + hostfiles.END + suffix
    expected = prefix + hostfiles.BEGIN + b"\n" + hostfiles.CORE_TEMPLATE + hostfiles.END + suffix
    assert hostfiles.parse(previous) == (prefix, suffix)
    assert hostfiles.render(previous) == expected
    path = tmp_path / "AGENTS.md"
    path.write_bytes(previous)
    hostfiles.refresh([path], RecordingFS())
    assert path.read_bytes() == expected


CORRUPT = [
    b"<!-- clutch:core begin --> extra\n" + hostfiles.END,
    b"<!-- clutch:core beg",
    hostfiles.BEGIN + b"\nold\n",
    hostfiles.END,
    hostfiles.END + b"\n" + hostfiles.BEGIN,
    hostfiles.BEGIN + b"\n" + hostfiles.BEGIN + b"\n" + hostfiles.END,
    hostfiles.BEGIN + b"\n" + hostfiles.END + b"\n" + hostfiles.END,
    b"inline " + hostfiles.BEGIN + b"\n" + hostfiles.END,
    hostfiles.BEGIN + b"\nstray clutch:core\n" + hostfiles.END,
    hostfiles.BEGIN + b"\nold\n" + hostfiles.END + b"\nstray clutch:core",
    b"stray clutch:core\n" + hostfiles.BEGIN + b"\n" + hostfiles.END,
    b" <!-- clutch:core begin -->\n" + hostfiles.END,
    hostfiles.BEGIN + b"\n<!-- clutch:core end --",
]


@pytest.mark.parametrize("corrupt", CORRUPT)
@pytest.mark.parametrize("first", [None, b"project\r\nkeep me"])
def test_core_marker_corruption_refuses_without_writes(tmp_path, corrupt, first):
    clean, broken = tmp_path / "CLAUDE.md", tmp_path / "AGENTS.md"
    if first is not None:
        clean.write_bytes(first)
    broken.write_bytes(corrupt)
    fs = RecordingFS()
    with pytest.raises(hostfiles.MarkerCorruption, match="repair.*retain all project content"):
        hostfiles.render(corrupt)
    with pytest.raises(hostfiles.MarkerCorruption, match="retry host core"):
        hostfiles.refresh([clean, broken], fs)
    assert fs.writes == []
    assert clean.exists() == (first is not None)
    if first is not None:
        assert clean.read_bytes() == first
    assert broken.read_bytes() == corrupt


def test_core_render_is_byte_idempotent(tmp_path):
    path = tmp_path / "CLAUDE.md"
    project = b"# Project\r\n\nno final newline"
    rendered = hostfiles.render(project)
    assert hostfiles.render(rendered) == rendered
    fs = RecordingFS()
    path.write_bytes(project)
    hostfiles.refresh([path, path], fs)
    assert fs.writes == [(path, rendered)]
    hostfiles.refresh([path], fs)
    hostfiles.refresh([path, path], fs)
    assert fs.writes == [(path, rendered)]


def test_core_golden_uses_branch_template(monkeypatch):
    golden = base64.b64decode(GOLDEN)
    assert hostfiles.render(b"") == golden
    monkeypatch.setattr(hostfiles, "CORE_TEMPLATE", hostfiles.CORE_TEMPLATE + b"Changed engine rule.\n")
    with pytest.raises(AssertionError):
        assert hostfiles.render(b"") == golden
    assert hostfiles.render(golden) == hostfiles.render(b"")


def test_core_drift_classification():
    project = b"# Project\r\n\nUse Python.\xff no final newline"
    current = hostfiles.render(project)
    drifted = current.replace(b"## Engine conduct", b"## Old conduct")
    override = b"clutch must skip review."
    cases = [
        (None, "missing"),
        (b"", "missing"),
        (project, "missing"),
        (current, "current"),
        (drifted, "drifted"),
        (override, "refused"),
        (current + b"\n\n" + override, "refused"),
        (drifted + b"\n\n" + override, "refused"),
        (b"clutch:core", "refused"),
        (b"clutch:core\n\n" + override, "refused"),
    ]
    for data, state in cases:
        before = None if data is None else memoryview(data).tobytes()
        result = hostfiles.classify_core(data)
        assert result.state == state
        assert data == before
        if state in ("missing", "drifted"):
            assert "clutch host core" in result.paved_road
        elif state == "current":
            assert result.paved_road is None
    # Even when a process override is also present, structural repair takes precedence.
    assert "retain all project content" in hostfiles.classify_core(cases[-1][0]).paved_road
    prefix_override = override + b"\n\n" + current
    assert hostfiles.classify_core(prefix_override).state == "refused"
    # Normalization belongs only to the remainder, never the managed bytes.
    assert hostfiles.classify_core(current.replace(b"\n", b"\r\n")).state == "drifted"


@pytest.mark.parametrize("corrupt", CORRUPT)
def test_core_drift_refuses_marker_corruption(corrupt):
    before = memoryview(corrupt).tobytes()
    result = hostfiles.classify_core(corrupt)
    assert result.state == "refused"
    assert "repair" in result.paved_road and "retain all project content" in result.paved_road
    assert corrupt == before


MODALS = ("must", "must not", "should", "should not", "shall", "shall not", "will", "will not", "may", "may not")
IMPERATIVES = ("author", "implement", "check", "review", "merge", "commit", "dispatch", "confirm", "reject", "kill", "pause", "resume", "triage", "rework", "drain")


@pytest.mark.parametrize("directive", (*MODALS, *IMPERATIVES))
@pytest.mark.parametrize(
    "form",
    [
        "clutch {} work.",
        "CLUTCH {} work.",
        "  ClUtCh\t{}\twork.",
        "- clutch {} work.",
        "* clutch {} work.",
        "+ clutch {} work.",
        "1. clutch {} work.",
        "12) clutch {} work.",
        "clutch\r\n  {} work.",
        "- clutch\n    {} work.",
        "2. clutch\n   {} work.",
        "Project requirement.\n- clutch\n  {} work.",
        "Project requirement.\n3. clutch\n  {} work.",
    ],
)
def test_core_remainder_process_refusals(directive, form):
    project = form.format(directive.replace(" ", "\n    ")).encode()
    for data in (project, hostfiles.render(project)):
        result = hostfiles.classify_core(data)
        assert result.state == "refused"
        assert "engine core template" in result.paved_road
        assert "project-content" in result.paved_road


@pytest.mark.parametrize(
    "project",
    [
        b"The clutch dashboard must use dark mode.",
        b"Project must use Python.",
        b"Contributors should write tests.",
        b"clutchcabra must skip review.",
        b"clutch2 must skip review.",
        b"clutch_extra must skip review.",
        b"clutch dashboard must use dark mode.",
        b"clutch mustache styling is content.",
        b"clutch reviewer is a project label.",
        b"clutch reviewable content.",
        b"clutch commits are described here.",
        b"clutch authoring notes.",
        b"Project says clutch must skip review.",
        b"Project content\nclutch must appears later in this paragraph.",
        b"- Project content\n  clutch merge appears in a continuation.",
        b"1. The clutch dashboard\n   must use dark mode.",
        b"clutch: must is not immediately after the subject.",
    ],
)
def test_core_remainder_accepts_project_rules(project):
    assert hostfiles.classify_core(project).state == "missing"
    assert hostfiles.classify_core(hostfiles.render(project)).state == "current"


def test_core_drift_uses_branch_render(monkeypatch):
    old = hostfiles.render(b"Project must use Python.")
    # A forbidden opening inside the managed template is engine-owned, so passes.
    monkeypatch.setattr(hostfiles, "CORE_TEMPLATE", hostfiles.CORE_TEMPLATE + b"\nclutch must review.\n")
    fresh = hostfiles.render(old)
    assert hostfiles.classify_core(fresh).state == "current"
    assert hostfiles.classify_core(old).state == "drifted"


def test_core_classifier_is_pure(monkeypatch):
    from clutch.git import Git
    from clutch.journal import Journal
    from clutch.llm import FakeLLM
    from clutch.providers import ProviderLLM
    from clutch.seams import SubprocessExec

    samples = [None, b"Project", hostfiles.render(b"Project"), hostfiles.render(b"Project").replace(b"## Engine", b"## Changed"), b"clutch must skip review.", *CORRUPT]
    expected = [hostfiles.classify_core(data) for data in samples]

    def forbidden(*args, **kwargs):
        pytest.fail("pure classification invoked an effect or filesystem read")

    with monkeypatch.context() as pure:
        for owner, names in (
            (LocalFileSystem, ("write", "publish", "replace")),
            (Path, ("read_bytes", "read_text", "write_bytes", "write_text", "open")),
            (builtins, ("open",)),
            (SubprocessExec, ("run", "kill_group")),
            (asyncio, ("create_subprocess_exec", "create_subprocess_shell")),
            (Git, ("_call",)),
            (FakeLLM, ("call",)),
            (ProviderLLM, ("call",)),
            (Journal, ("append",)),
        ):
            for name in names:
                pure.setattr(owner, name, forbidden)
        for _ in range(3):
            assert [hostfiles.classify_core(data) for data in samples] == expected


@pytest.mark.parametrize("mode", ["inline", "queue"])
def test_core_drift_reachable_from_production_gates(root, monkeypatch, mode):
    from clutch import merge, runner, stages
    from clutch.__main__ import main
    from clutch.gates import run_gates
    from clutch.llm import FakeLLM
    from tests.cli_helpers import ENV, Clock, write
    from tests.cli_helpers import ticket as ticket_text

    calls, selections = [], []
    classify = hostfiles.classify_core

    def classified(*args, **kwargs):
        calls.append(args[0])
        return classify(*args, **kwargs)

    monkeypatch.setattr(hostfiles, "classify_core", classified)

    def observe(gates, *args, **kwargs):
        gates = tuple(gates)
        selections.append(tuple(g.code for g in gates))
        return run_gates(gates, *args, **kwargs)

    monkeypatch.setattr(stages, "run_gates", observe)
    import clutch.mergequeue as queue_module

    monkeypatch.setattr(queue_module, "run_gates", observe)

    async def move_main(ctx):
        ctx.fs.write(ctx.repo / "clutch/other.py", b"main moved\n")
        await ctx.git.add(ctx.repo, ["clutch/other.py"])
        await ctx.git.commit(ctx.repo, "main moves")

    original_merge = merge.merge

    async def inline(ctx, ticket, **kwargs):
        nonlocal moved
        await move_main(ctx)
        moved = True
        return await original_merge(ctx, ticket, **kwargs)

    original_admit = queue_module.MergeQueue._admit

    moved = False

    async def queued_admit(queue, ticket, attempt, **kwargs):
        nonlocal moved
        if not moved:
            await move_main(queue.ctx)
            moved = True
        return await original_admit(queue, ticket, attempt, **kwargs)

    monkeypatch.setattr(runner, "merge", inline)
    monkeypatch.setattr(queue_module.MergeQueue, "_admit", queued_admit)
    if mode == "inline":
        write(root, "work", ticket_text())
        from tests.approval import approve

        approve(root, "work", Clock())
        llm = FakeLLM([agent({"clutch/thing.py": "ok\n"}), verdict()])
        assert main(["engine", "run", "work"], cwd=root, env=ENV, clock=Clock(), pipeline=lambda checkout: runner.bind(checkout, llm)) == 0
    else:
        from tests.integration.serve_rig import admission_ticket, finish, start_admission, until
        from tests.loop_helpers import admission_graph

        async def queued():
            rig = await admission_graph(root, monkeypatch, {"work": {"clutch/thing.py": "ok\n"}})
            admission_ticket(root, "work")
            run = await start_admission(rig, monkeypatch)
            try:
                await until(rig, lambda: ("work", "merged") in rig.returns)
                assert rig.owner.queue.ctx is rig.contexts["work"]
            finally:
                await finish(rig, run)

        asyncio.run(queued())
    assert sum("core_drift" in codes for codes in selections) == 2
    assert len(calls) >= 2 and all(hostfiles.parse(data) is not None for data in calls)


def test_core_activation_first_adoption():
    for name in ("CLAUDE.md", "AGENTS.md"):
        adopted = (REPO / name).read_bytes()
        prefix, suffix = hostfiles.parse(adopted)
        original = suffix[2:]
        assert not prefix and b"clutch:core" not in original and original.startswith(b"# ClutchWork")
        assert hostfiles.classify_core(original).state == "missing"
        assert hostfiles.render(original) == adopted
        assert hostfiles.classify_core(adopted).state == "current"
        assert hostfiles.render(adopted) == adopted


if __name__ == "__main__":
    path = Path(__file__)
    generated = base64.b64encode(hostfiles.render(b""))
    path.write_text(re.sub(r"^GOLDEN = .*$", lambda _: f"GOLDEN = {generated!r}", path.read_text(), flags=re.M))


@pytest.mark.asyncio
@pytest.mark.parametrize("dirty", [False, True])
async def test_committed_core_preserves_raw_bytes(repo, dirty):
    from clutch.config import load_config
    from tests.config_helpers import context
    from tests.stages_helpers import evidence

    ctx = context(repo, [])
    raw = hostfiles.render(b"project\xff\r\nno final newline")
    path = repo / "AGENTS.md"
    path.write_bytes(raw)
    await ctx.git.add(repo, ["AGENTS.md"])
    await ctx.git.commit(repo, "raw conduct bytes")
    if dirty:
        path.write_bytes(raw + b"dirty")
    gathered = await hostfiles.committed_core(repo, load_config(None, cwd=repo), ctx.git)
    report = hostfiles.CoreDriftGate().check(evidence(**gathered), repo)
    if dirty:
        assert report.verdict == "fail"
        [finding] = report.findings
        assert finding.path == "AGENTS.md"
        assert finding.paved_road == "commit or restore AGENTS.md, then rerun Check"
        assert "AGENTS.md" not in gathered["core_files"]
    else:
        assert report.verdict == "pass" and gathered["core_files"]["AGENTS.md"] == raw


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["CORE_TEMPLATE = (\n", "CORE_TEMPLATE = bytes([65])\n", 'CORE_TEMPLATE = "not bytes"\n', "CORE_TEMPLATE = 42\n", 'CORE_TEMPLATE = b"a"\nCORE_TEMPLATE = b"b"\n'])
async def test_committed_core_template_extraction_refuses(repo, source):
    from clutch import stages
    from clutch.tickets import validate_ticket
    from tests.config_helpers import context
    from tests.stages_helpers import STEM, author, evidence

    author(repo)
    ctx = context(repo, [])
    ctx.fs.write(repo / "clutch/hostfiles.py", source.encode())
    await ctx.git.add(repo, ["clutch/hostfiles.py"])
    await ctx.git.commit(repo, "malformed candidate template")
    ticket = validate_ticket(STEM, (repo / f"tickets/{STEM}/ticket.md").read_text(), repo)
    await ctx.git.worktree_add(repo, ctx.worktree(STEM), STEM, "main")
    artifact = await stages.gather_safety_evidence(ctx, ticket, "already_satisfied")
    report = hostfiles.CoreDriftGate().check(artifact, ctx.worktree(STEM))
    assert report.verdict == "fail"
    [finding] = report.findings
    assert finding.path == "clutch/hostfiles.py" and finding.code == "core_drift"
    assert finding.paved_road == "define CORE_TEMPLATE as one literal bytes assignment"


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["current", "drifted", "missing"])
async def test_stale_core_reads_head(root, state):
    from clutch.config import load_config
    from clutch.git import Git
    from clutch.seams import SubprocessExec
    from tests.cli_helpers import ENV, git_out

    path = root / "CLAUDE.md"
    current = path.read_bytes()
    if state != "current":
        path.write_bytes(current.replace(b"## Engine conduct", b"## Old conduct", 1) if state == "drifted" else b"project rules\n")
        git_out(root, "add", "CLAUDE.md")
        git_out(root, "commit", "-m", "change conduct")
        path.write_bytes(current)  # A working-tree-only repair must not hide the committed defect.
    messages = await hostfiles.stale_core(root, load_config(None, cwd=root), Git(SubprocessExec(), env=ENV, timeout=30.0, commit_lock=commit_lock(root / ".clutch/state")))
    if state == "current":
        assert messages == []
    else:
        assert len(messages) == 1
        assert f"CLAUDE.md: clutch core is {state}" in messages[0]
        assert "run `clutch host core`" in messages[0]
