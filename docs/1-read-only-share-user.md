# 1. A read-only account on the photo share

The service only ever reads photos, so give it its own account that **cannot change or delete anything**. If the server running the service were ever compromised, your originals would still be safe.

## Linux with Samba

On the machine that shares the photos:

1. Create a system user with no home folder and no login shell:
   ```sh
   sudo useradd --system --no-create-home --shell /usr/sbin/nologin screensaver
   ```
   On Arch Linux the shell is `/usr/bin/nologin`.

2. Give it a Samba password (Samba keeps its own password list):
   ```sh
   sudo smbpasswd -a screensaver
   ```

3. In `/etc/samba/smb.conf`, in the section of the share that holds your photos, add the account to `valid users` and to `read list`. Accounts in `read list` are read-only even when the share itself is writable:
   ```ini
   [photos]
   path = /srv/photos
   valid users = alice, screensaver
   read list = screensaver
   ```
   If the share already has these lines, append `screensaver` to them rather than adding new ones.

4. Check the file and reload Samba:
   ```sh
   testparm -s >/dev/null && sudo systemctl reload smb    # Debian/Ubuntu: smbd
   ```

5. The account also needs read permission on the files themselves. Most photo folders are readable by everyone (`-rw-r--r--`); if yours are not, grant read access with a group or an ACL rather than loosening the share.

## Synology, QNAP, TrueNAS and Windows

Create a new local user in the NAS or Windows settings, then grant it **read-only** permission on the photo share or folder and nothing else. Disable any services the user does not need (SSH, apps, admin access).

## Verify

From any machine with `smbclient`:

```sh
smbclient //nas.local/photos -U screensaver -c 'ls Pictures\*'      # should list your folders
smbclient //nas.local/photos -U screensaver -c 'mkdir write-test'   # must fail with ACCESS_DENIED
```

Next: [2. Network and firewall](2-network.md)
