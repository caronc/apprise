## Packaging
This directory contains any supporting files to grant usage of Apprise in various distributions.

Let me know if you'd like to help me host on more platforms or can offer to do it yourself!

### RPM Based Packages
* [EPEL](https://fedoraproject.org/wiki/EPEL) based distributions are only supported if they are of v9 or higher. This includes:
   * Red Hat 9.x (or higher)
   * Oracle Linux 9.x (or higher)
   * Rocky Linux 9.x (or higher)
   * Alma Linux 9.x (or higher)

[Fedora](https://fedoraproject.org/) is also supported, for every release the Fedora Project still maintains.

Provided you are connected to the [EPEL repositories](https://fedoraproject.org/wiki/EPEL), the following will just work for you:
```bash
# python3-apprise: contains all you need to develop with apprise
# apprise: provides the 'apprise' administrative tool
dnf install python3-apprise apprise
```

You can build your own rpm packages with the following:
* EPEL10 (Rocky/RedHat/Oracle Linux)
   ```bash
   tox -e build-el10-rpm
   ```

* EPEL9 (Rocky/RedHat/Oracle Linux)
   ```bash
   tox -e build-el9-rpm
   ```

* Fedora 44
   ```bash
   tox -e build-f44-rpm
   ```

* Fedora Rawhide
   ```bash
   tox -e build-rawhide-rpm
   ```

## Man Pages Information
The man page is generated using [Ronn-NG](https://github.com/apjanke/ronn-ng).
 - Content is written in **man/apprise.md**, following
   [the format described on the Ronn-NG site](https://github.com/apjanke/ronn-ng/blob/main/man/ronn-format.7.ronn).
 - It is then used to generate **man/apprise.1**, which is used by distributions, and **man/apprise.1.html**.

The easiest way to generate the new man page after updating the `.md` file is:
```bash
# rebuild man page
tox -e man
```
