"""Windows privacy: create Maria's folders privately, and verify that they are.

On Linux and macOS privacy is a permission mode (``paths.py`` sets 0700 folders
and 0600 files). On Windows it is an access-control list (ACL), and a folder
inherits its parent's list unless told otherwise. A data folder placed in
``C:\\Maria`` would inherit "Authenticated Users: Modify" from the drive root, and
everyone who signs in to the computer could read the conversations, the memory
journal, the note index and the API keys.

So Maria:

* creates each of her folders with an explicit, *protected* list: full control
  for you, SYSTEM and the Administrators group, inherited by everything inside,
  and nothing inherited from the parent;
* checks existing folders: the owner must be you, SYSTEM or Administrators, and
  no entry may grant anything beyond trivial attributes to anyone else
  (Everyone, Users, Authenticated Users, Guests, another account...). Entries
  of kinds she cannot interpret count as problems, not as passes;
* never loosens permissions, and only tightens her *own* folders when asked
  (``maria doctor --repair``).

The rules and the ACL/SID parsing are plain Python over raw bytes, so they are
tested on every platform; only reading and writing the descriptors uses the
Windows API (``advapi32`` through ``ctypes``).
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import struct

SYSTEM = "S-1-5-18"
ADMINISTRATORS = "S-1-5-32-544"
OWNER_RIGHTS = "S-1-3-4"
CREATOR_OWNER = "S-1-3-0"

WELL_KNOWN = {
    "S-1-1-0": "Everyone", "S-1-5-11": "Authenticated Users", "S-1-5-32-545": "Users", "S-1-5-32-546": "Guests",
    "S-1-5-7": "Anonymous", "S-1-5-4": "Interactive users", "S-1-5-2": "Network users", "S-1-5-32-547": "Power Users",
    "S-1-5-32-555": "Remote Desktop Users", "S-1-15-2-1": "All app packages", "S-1-3-1": "Creator group",
}

ACCESS_ALLOWED = 0x0
ACCESS_DENIED = 0x1
INHERIT_ONLY = 0x08
OBJECT_INHERIT = 0x01
CONTAINER_INHERIT = 0x02
# Rights that reveal nothing and change nothing: wait on the handle, read the ACL itself, read timestamps/attributes.
HARMLESS_RIGHTS = 0x00100000 | 0x00020000 | 0x00000080


class PrivacyError(OSError):
    """The folder's permissions could not be read, set or trusted."""


@dataclass(frozen=True)
class Ace:
    kind: int
    flags: int
    mask: int
    sid: str


# -- pure parsing -----------------------------------------------------------------------------------------------------
def parse_sid(data: bytes) -> str:
    """Binary SID -> 'S-1-5-21-...'."""
    if len(data) < 8:
        raise PrivacyError("A security identifier was truncated.")
    revision, count = data[0], data[1]
    if len(data) < 8 + 4 * count:
        raise PrivacyError("A security identifier was truncated.")
    authority = int.from_bytes(data[2:8], "big")
    subs = struct.unpack_from(f"<{count}I", data, 8)
    return "S-" + "-".join(str(part) for part in (revision, authority, *subs))


def sid_bytes(sid: str) -> bytes:
    """'S-1-5-21-...' -> binary SID (used to build test fixtures and descriptors)."""
    parts = sid.split("-")
    if len(parts) < 3 or parts[0] != "S":
        raise ValueError(f"Not a SID: {sid}")
    revision, authority, subs = int(parts[1]), int(parts[2]), [int(p) for p in parts[3:]]
    return bytes([revision, len(subs)]) + authority.to_bytes(6, "big") + struct.pack(f"<{len(subs)}I", *subs)


def parse_acl(data: bytes) -> list[Ace]:
    """Binary ACL -> entries. Entries of kinds other than allow/deny keep their kind and an empty SID."""
    if len(data) < 8:
        raise PrivacyError("An access-control list was truncated.")
    _revision, _sbz1, size, count, _sbz2 = struct.unpack_from("<BBHHH", data, 0)
    if size > len(data):
        raise PrivacyError("An access-control list was truncated.")
    aces, offset = [], 8
    for _ in range(count):
        if offset + 4 > size:
            raise PrivacyError("An access-control entry was truncated.")
        kind, flags, ace_size = struct.unpack_from("<BBH", data, offset)
        if ace_size < 4 or offset + ace_size > size:
            raise PrivacyError("An access-control entry was malformed.")
        if kind in (ACCESS_ALLOWED, ACCESS_DENIED):
            mask = struct.unpack_from("<I", data, offset + 4)[0]
            sid = parse_sid(data[offset + 8: offset + ace_size])
        else:
            mask, sid = 0, ""
        aces.append(Ace(kind, flags, mask, sid))
        offset += ace_size
    return aces


def build_acl(aces: list[Ace]) -> bytes:
    """Entries -> binary ACL (for tests and for describing a private list)."""
    body = b""
    for ace in aces:
        sid = sid_bytes(ace.sid) if ace.sid else b""
        payload = struct.pack("<I", ace.mask) + sid
        body += struct.pack("<BBH", ace.kind, ace.flags, 4 + len(payload)) + payload
    return struct.pack("<BBHHH", 2, 0, 8 + len(body), len(aces), 0) + body


def describe(sid: str) -> str:
    return WELL_KNOWN.get(sid, f"another account ({sid})")


def assess(owner: str, aces: list[Ace] | None, user: str, *, directory: bool) -> list[str]:
    """Problems with a descriptor, in plain words. An empty list means private.

    ``aces`` is ``None`` for a *null* DACL, which grants everyone everything.
    """
    trusted = {user, SYSTEM, ADMINISTRATORS}
    problems: list[str] = []
    if aces is None:
        return ["has no access list at all, so anyone can open it"]
    if owner not in trusted:
        problems.append(f"is owned by {describe(owner)}")
    allowed = trusted | {OWNER_RIGHTS, CREATOR_OWNER}
    seen: set[str] = set()
    for ace in aces:
        if ace.kind == ACCESS_DENIED:
            continue          # denials only ever take access away
        if ace.kind != ACCESS_ALLOWED:
            problems.append(f"has an access entry of a kind Maria cannot check (type {ace.kind})")
            continue
        if ace.sid in allowed or not ace.mask & ~HARMLESS_RIGHTS:
            continue
        if ace.sid not in seen:
            seen.add(ace.sid)
            later = " (for new files inside it)" if ace.flags & INHERIT_ONLY else ""
            problems.append(f"lets {describe(ace.sid)} open it{later}")
    if directory and not any(ace.kind == ACCESS_ALLOWED and ace.flags & (OBJECT_INHERIT | CONTAINER_INHERIT)
                             and ace.sid in trusted | {CREATOR_OWNER} for ace in aces):
        problems.append("does not pass private permissions on to the files inside it")
    return problems


def private_sddl(user: str) -> str:
    """Protected DACL: full control for you, SYSTEM and Administrators, inherited by files and folders inside."""
    return f"D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"


# -- the Windows API --------------------------------------------------------------------------------------------------
_SE_FILE_OBJECT = 1
_OWNER_INFO = 0x00000001
_DACL_INFO = 0x00000004
_PROTECTED_DACL = 0x80000000
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_ERROR_ALREADY_EXISTS = 183


def _api():
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    void_p = ctypes.c_void_p
    advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(void_p),
                                             ctypes.POINTER(void_p), ctypes.POINTER(void_p), ctypes.POINTER(void_p),
                                             ctypes.POINTER(void_p)]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, void_p, void_p, void_p,
                                             void_p]
    advapi.SetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.GetLengthSid.argtypes = [void_p]
    advapi.GetLengthSid.restype = wintypes.DWORD
    advapi.IsValidSid.argtypes = [void_p]
    advapi.IsValidSid.restype = wintypes.BOOL
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, void_p, wintypes.DWORD,
                                           ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(void_p), ctypes.POINTER(wintypes.ULONG)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    advapi.GetSecurityDescriptorDacl.argtypes = [void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(void_p),
                                                 ctypes.POINTER(wintypes.BOOL)]
    advapi.GetSecurityDescriptorDacl.restype = wintypes.BOOL
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [void_p]
    kernel.LocalFree.restype = void_p
    kernel.CreateDirectoryW.argtypes = [wintypes.LPCWSTR, void_p]
    kernel.CreateDirectoryW.restype = wintypes.BOOL
    return ctypes, wintypes, advapi, kernel


def _sid_at(ctypes, advapi, pointer) -> str:
    if not pointer or not advapi.IsValidSid(pointer):
        raise PrivacyError("Windows returned an invalid owner.")
    return parse_sid(ctypes.string_at(pointer, advapi.GetLengthSid(pointer)))


def current_user_sid() -> str:
    ctypes, wintypes, advapi, kernel = _api()
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise PrivacyError("Could not read your Windows identity.")
    try:
        needed = wintypes.DWORD()
        advapi.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        if not needed.value:
            raise PrivacyError("Could not read your Windows identity.")
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi.GetTokenInformation(token, _TOKEN_USER, buffer, needed, ctypes.byref(needed)):
            raise PrivacyError("Could not read your Windows identity.")
        sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]   # TOKEN_USER.User.Sid
        return _sid_at(ctypes, advapi, sid_pointer)
    finally:
        kernel.CloseHandle(token)


def read_security(path: Path) -> tuple[str, list[Ace] | None]:
    """(owner SID, entries) of a file or folder; entries are ``None`` for a null DACL."""
    ctypes, _wintypes, advapi, kernel = _api()
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    status = advapi.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _OWNER_INFO | _DACL_INFO, ctypes.byref(owner),
                                          None, ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if status != 0:
        raise PrivacyError(f"Could not read the permissions of {path} (Windows error {status}).")
    try:
        owner_sid = _sid_at(ctypes, advapi, owner.value)
        if not dacl.value:
            return owner_sid, None
        size = struct.unpack_from("<BBHHH", ctypes.string_at(dacl.value, 8))[2]
        return owner_sid, parse_acl(ctypes.string_at(dacl.value, size))
    finally:
        kernel.LocalFree(descriptor)


def _private_descriptor(ctypes, wintypes, advapi):
    descriptor, size = ctypes.c_void_p(), wintypes.ULONG()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(private_sddl(current_user_sid()), 1,
                                                                       ctypes.byref(descriptor), ctypes.byref(size)):
        raise PrivacyError("Could not prepare private Windows permissions.")
    return descriptor


def create_private_dir(path: Path) -> None:
    """Create one folder (its parent must exist) with the protected private list."""
    ctypes, wintypes, advapi, kernel = _api()

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", wintypes.BOOL)]

    descriptor = _private_descriptor(ctypes, wintypes, advapi)
    try:
        attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor.value, False)
        if not kernel.CreateDirectoryW(str(path), ctypes.byref(attributes)):
            error = ctypes.get_last_error()
            if error != _ERROR_ALREADY_EXISTS:
                raise PrivacyError(f"Could not create the private folder {path} (Windows error {error}).")
    finally:
        kernel.LocalFree(descriptor)


def make_private(path: Path) -> None:
    """Replace a folder's list with the protected private one. Only for Maria's own folders, when asked."""
    ctypes, wintypes, advapi, kernel = _api()
    descriptor = _private_descriptor(ctypes, wintypes, advapi)
    try:
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not advapi.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl),
                                                ctypes.byref(defaulted)) or not present.value:
            raise PrivacyError("Could not prepare private Windows permissions.")
        status = advapi.SetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _DACL_INFO | _PROTECTED_DACL, None, None,
                                              dacl, None)
        if status != 0:
            raise PrivacyError(f"Could not change the permissions of {path} (Windows error {status}).")
    finally:
        kernel.LocalFree(descriptor)


# -- what the rest of Maria calls ---------------------------------------------------------------------------------------
def is_windows() -> bool:
    return os.name == "nt"


def check(path: Path, *, user: str | None = None) -> list[str]:
    """Problems with one existing path ('' list when private). Windows only; elsewhere always []."""
    if not is_windows() or not path.exists():
        return []
    try:
        owner, aces = read_security(path)
        return assess(owner, aces, user or current_user_sid(), directory=path.is_dir())
    except PrivacyError as exc:
        return [str(exc)]
