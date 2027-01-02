# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.
###################################################################
%if 0%{?_module_build}
%bcond_with tests
%else
# When bootstrapping Python, we cannot test this yet
%bcond_without tests
%endif

# Handling of new python building structure (for backwards compatiblity)
%global legacy_python_build 0
%if 0%{?fedora} && 0%{?fedora} <= 29
%global legacy_python_build 1
%endif
%if 0%{?rhel} && 0%{?rhel} <= 9
%global legacy_python_build 1
%endif

# EL10 ships setuptools 69, which cannot read the newer license setting
%global old_license_format 0
%if 0%{?rhel} == 10
%global old_license_format 1
%endif

%global pypi_name apprise

# Use up to 8 test workers; builders can lower this with _smp_ncpus_max
%global pytest_workers %{lua: print(math.min(8, tonumber(rpm.expand("%{_smp_build_ncpus}")) or 1))}

# Handle rpmlint false positives
# - Prevent warnings:
#    en_US ntfy -> notify
#    en_US httpSMS -> HTTP
#
# rpmlint: ignore-spelling httpSMS ntfy

# - RHEL9 does not recognize: BSD-2-Clause which is correct
#
# rpmlint: ignore invalid-license

%global common_description %{expand: \
Apprise is a Python package that simplifies access to many popular \
notification services. It supports sending alerts to platforms such as: \
\
`46elks`, `800.com`, `Adafruit IO`, `AfricasTalking`, `Amonit`, `AMQP`, \
`anypush`, `Apprise API`, `APRS`, `ArabyBot`, \
`AWS End User Messaging Social`, `AWS SES`, `AWS SNS`, `Bale`, \
`Azure Communication Services`, `Bark`, `Beepo`, \
`Better Stack`, `Blink(1)`, `BlueSky`, \
`Brevo`, `Burst SMS`, `BulkSMS`, `BulkVS`, `CallMeBot`, \
`CallMeMCP`, \
`Chanify`, `ClawdCall`, `Clickatell`, `ClickSend`, `CM.com`, `CUPS`, \
`DAPNET`, `Delta Chat`, `DingTalk`, `Discord`, \
`Dot. (Quote/0)`, `E-Mail`, `EasySendSMS`, `EchoNotify`, `Emby`, \
`Evolution API`, `Exotel`, \
`Faraz SMS`, `FCM`, `Feishu`, `FireHydrant`, `Flock`, `Flowtriq`, `Fluxer`, \
`Free Mobile`, `GatewayAPI`, `GitHub`, `GoAlert`, `Google Chat`, `Gorush`, \
`Gotify`, `Groundmail`, `GroupMe`, \
`Growl`, `Guilded`, `Gupshup`, `Home Assistant`, `hook2push`, \
`httpSMS`, \
`HumHub`, `IFTTT`, `ilert`, `incident.io`, `Infobip`, `Instagram`, `IPP`, \
`IRC`, `Jellyfin`, `Jira`, `Join`, `KakaoTalk`, `Kaleyra`, `Kavenegar`, \
`KODI`, `Kook`, `Kudosity`, `Kumulos`, `LaMetric`, `Lark`, `Lauther`, \
`LFG Alarm`, `Line`, `MacOSX`, `Mailgun`, \
`MailerSend`, \
`Mastodon`, \
`Mattermost`, `Matrix`, `MAX`, `MessageBird`, \
`Microsoft Windows`, \
`Microsoft Teams`, `Misskey`, `Mobile Message`, \
`MQTT`, `MSG91`, `MyAndroid`, `Nexmo`, `Nextcloud`, \
`NextcloudTalk`, `NextMsg`, `Nostr`, `Notica`, `Notifiarr`, `Notifico`, \
`Notifly`, `Notify!`, `Notifyre`, `Nowlark`, \
`ntfy`, `Octopush`, `Office365`, `OneBot`, `OneSignal`, \
`Opsgenie`, `OpsiMate`, `Opush`, `PagerDuty`, \
`PagerTree`, `ParsePlatform`, `pingaling`, `Pinglet`, `Pingram`, \
`Plivo`, `Prowl`, \
`Postmark`, `Pushalot`, `PushBullet`, \
`Pushjet`, `PushMe`, `Pushover`, `Pushplus`, `PushSafer`, `PushWard`, \
`Pushy`, `PushDeer`, \
`QQ Push`, `Revolt`, `Reddit`, `Resend`, `RingCentral`, `Rocket.Chat`, \
`RSyslog`, `SelfPing`, `SendGrid`, \
`SendPulse`, `Sequenzy`, `ServerChan`, `SerwerSMS`, \
`Session Open Group Server`, `Seven`, `SFR`, \
`Signal`, `Signalgrid`, `SIGNL4`, `Simplepush`, \
`Sinch`, `Slack`, `SMPP`, `SMSC`, `SMSEagle`, `SMS Manager`, `SMSTunnel`, \
`SMTP2Go`, \
`Sparetext`, `SparkPost`, `Splunk`, `Spike`, `Spug Push`, `Squadcast`, \
`Stackfield`, `Stoat`, `Super Toasty`, \
`Streamlabs`, `Stride`, `SupaBird`, \
`swiftDialog`, `Synology Chat`, `Syslog`, `Taskade`, `TeamPager`, \
`Techulus Push`, `Telegram`, \
`Telesign`, `Telnyx`, `Teltonika`, `textbee`, \
`Threema Gateway`, `Todoist Comms`, `Trigv`, `Twilio`, `Twitter`, \
`Twist`, `Unlimited Messaging`, `Vapid`, \
`Viber`, `VictorOps`, `Vikunja`, `VK`, `Voipms`, `Vonage`, `WAHA`, `WAYVZ`, \
`WebPush`, `WeChat (WeCom)`, `WeCom Bot`, `Whapi.Cloud`, \
`WhatsApp`, `Webex Teams`, `WirePusher`, `Workflows`, `WPUSH`, \
`WxPusher`, `XBMC`, `xMatters`, `XMPP`, `YouLMK`, `Zalo`, `Zoho Cliq`, \
`Zoom`, and `Zulip`.}

Name:           python-%{pypi_name}
Version:        2.5.1
Release:        1%{?dist}
Summary:        A simple wrapper to many popular notification services used today
License:        BSD-2-Clause
URL:            https://github.com/caronc/%{pypi_name}
Source0:        %{url}/archive/v%{version}/%{pypi_name}-%{version}.tar.gz
BuildArch:      noarch

%description %{common_description}

%package -n %{pypi_name}
Summary: Notify messaging platforms from the command line

Obsoletes: %{pypi_name} < %{version}-%{release}
Provides: %{pypi_name} = %{version}-%{release}

Requires: python3dist(click) >= 5.0
Requires: python%{python3_pkgversion}-%{pypi_name} = %{version}-%{release}

%description -n %{pypi_name}
An accompanied CLI tool that can be used as part of Apprise
to issue notifications from the command line to you favorite
services.

%package -n python%{python3_pkgversion}-%{pypi_name}
Summary: A simple wrapper to many popular notification services used today

Obsoletes: python%{python3_pkgversion}-%{pypi_name} < %{version}-%{release}
%{?python_provide:%python_provide python%{python3_pkgversion}-%{pypi_name}}

BuildRequires: gettext
BuildRequires: python%{python3_pkgversion}-devel

%if %{legacy_python_build}
BuildRequires: python3dist(setuptools)
%else
%if %{old_license_format}
BuildRequires: python3dist(setuptools) >= 69
%else
BuildRequires: python3dist(setuptools) >= 77.0.3
%endif
%endif

BuildRequires: python3dist(wheel)
BuildRequires: python3dist(requests)
BuildRequires: python3dist(urllib3)
BuildRequires: python3dist(requests-oauthlib)
BuildRequires: python3dist(click) >= 5.0
BuildRequires: python3dist(markdown)
BuildRequires: python3dist(pyyaml)
BuildRequires: python3dist(babel)
BuildRequires: python3dist(cryptography)
BuildRequires: python3dist(certifi)
BuildRequires: python3dist(tox)

%if %{with tests}
BuildRequires: python3dist(pytest)
BuildRequires: python3dist(pytest-mock)
BuildRequires: python3dist(pytest-xdist)
%endif

Requires: python3dist(requests)
Requires: python3dist(urllib3)
Requires: python3dist(requests-oauthlib)
Requires: python3dist(markdown)
Requires: python3dist(cryptography)
Requires: python3dist(certifi)
Requires: python3dist(pyyaml)

Recommends: python3dist(hidapi)
Recommends: python3dist(pika)
Recommends: python3dist(python-qpid-proton)
Recommends: python3dist(pynacl)
Recommends: python3dist(paho-mqtt) >= 2.1.0
Recommends: python3dist(slixmpp)

%if 0%{?legacy_python_build} == 0
# Logic for non-RHEL ≤ 9 systems
%generate_buildrequires
%pyproject_buildrequires
%endif

%description -n python%{python3_pkgversion}-%{pypi_name} %{common_description}

%prep
%autosetup -n %{pypi_name}-%{version}
%if %{old_license_format}
# Use the license format setuptools 69 understands
sed -i -e 's/"setuptools>=77\.0\.3"/"setuptools>=69"/' \
    -e 's/^license = "\(.*\)"$/license = { text = "\1" }/' \
    -e '/^license-files = /d' pyproject.toml
%endif

%build
%if %{legacy_python_build}
# backwards compatible
%py3_build
%else
%pyproject_wheel
%endif

%install
%if %{legacy_python_build}
# backwards compatible
%py3_install
# Compile gettext catalogues from SOURCE into the INSTALLED tree
pushd %{_builddir}/%{pypi_name}-%{version}
for po in apprise/i18n/*/LC_MESSAGES/apprise.po; do
    [ -f "$po" ] || continue
    langdir="$(dirname "${po#apprise/i18n/}")"
    outdir="%{buildroot}%{python3_sitelib}/%{pypi_name}/i18n/${langdir}"
    install -d "$outdir"
    msguniq --use-first -o "$po" "$po"
    msgfmt -o "${outdir}/apprise.mo" "$po"
done
%else
%pyproject_install
%pyproject_save_files apprise

# Compile gettext catalogues into the installed tree
pushd %{buildroot}%{python3_sitelib}/apprise/i18n
for po in */LC_MESSAGES/apprise.po; do
    [ -f "$po" ] || continue
    msguniq --use-first -o "$po" "$po"
    msgfmt -o "${po%.po}.mo" "$po"
done
%endif

popd

%{__install} -p -D -T -m 0644 packaging/man/%{pypi_name}.1 \
   %{buildroot}%{_mandir}/man1/%{pypi_name}.1

%if %{with tests}
%check
%if %{legacy_python_build}
# backwards compatible
LANG=C.UTF-8 PYTHONPATH=%{buildroot}%{python3_sitelib}:%{_builddir}/%{name}-%{version} py.test-%{python3_version} -n %{pytest_workers}
%else
%pytest -n %{pytest_workers}
%endif
%endif

%files -n python%{python3_pkgversion}-%{pypi_name}
%license LICENSE
%doc SECURITY.md README.md ACKNOWLEDGEMENTS.md CONTRIBUTING.md
%{python3_sitelib}/%{pypi_name}/
# Exclude i18n as it is handled below with the lang(spoken) tag below
%exclude %{python3_sitelib}/%{pypi_name}/cli.*
%exclude %{python3_sitelib}/%{pypi_name}/__pycache__/cli*.py?

%if %{legacy_python_build}
# Handle egg-info vs. dist-info based on build backend
%{python3_sitelib}/apprise-*.egg-info
# Legacy: include all compiled locales that we produced under the package tree
%lang(ar) %{python3_sitelib}/%{pypi_name}/i18n/ar/LC_MESSAGES/apprise.mo
%lang(de) %{python3_sitelib}/%{pypi_name}/i18n/de/LC_MESSAGES/apprise.mo
%lang(en) %{python3_sitelib}/%{pypi_name}/i18n/en/LC_MESSAGES/apprise.mo
%lang(es) %{python3_sitelib}/%{pypi_name}/i18n/es/LC_MESSAGES/apprise.mo
%lang(fr) %{python3_sitelib}/%{pypi_name}/i18n/fr/LC_MESSAGES/apprise.mo
%lang(hi) %{python3_sitelib}/%{pypi_name}/i18n/hi/LC_MESSAGES/apprise.mo
%lang(id) %{python3_sitelib}/%{pypi_name}/i18n/id/LC_MESSAGES/apprise.mo
%lang(it) %{python3_sitelib}/%{pypi_name}/i18n/it/LC_MESSAGES/apprise.mo
%lang(ja) %{python3_sitelib}/%{pypi_name}/i18n/ja/LC_MESSAGES/apprise.mo
%lang(ko) %{python3_sitelib}/%{pypi_name}/i18n/ko/LC_MESSAGES/apprise.mo
%lang(ms) %{python3_sitelib}/%{pypi_name}/i18n/ms/LC_MESSAGES/apprise.mo
%lang(nl) %{python3_sitelib}/%{pypi_name}/i18n/nl/LC_MESSAGES/apprise.mo
%lang(pl) %{python3_sitelib}/%{pypi_name}/i18n/pl/LC_MESSAGES/apprise.mo
%lang(pt) %{python3_sitelib}/%{pypi_name}/i18n/pt/LC_MESSAGES/apprise.mo
%lang(ru) %{python3_sitelib}/%{pypi_name}/i18n/ru/LC_MESSAGES/apprise.mo
%lang(th) %{python3_sitelib}/%{pypi_name}/i18n/th/LC_MESSAGES/apprise.mo
%lang(tl) %{python3_sitelib}/%{pypi_name}/i18n/tl/LC_MESSAGES/apprise.mo
%lang(tr) %{python3_sitelib}/%{pypi_name}/i18n/tr/LC_MESSAGES/apprise.mo
%lang(ur) %{python3_sitelib}/%{pypi_name}/i18n/ur/LC_MESSAGES/apprise.mo
%lang(vi) %{python3_sitelib}/%{pypi_name}/i18n/vi/LC_MESSAGES/apprise.mo
%lang(zh) %{python3_sitelib}/%{pypi_name}/i18n/zh/LC_MESSAGES/apprise.mo
%else
# Handle egg-info vs. dist-info based on build backend
%{python3_sitelib}/apprise-*.dist-info/
# Localised Files
%exclude %{python3_sitelib}/%{pypi_name}/i18n/
%lang(ar) %{python3_sitelib}/%{pypi_name}/i18n/ar/LC_MESSAGES/apprise.mo
%lang(de) %{python3_sitelib}/%{pypi_name}/i18n/de/LC_MESSAGES/apprise.mo
%lang(en) %{python3_sitelib}/%{pypi_name}/i18n/en/LC_MESSAGES/apprise.mo
%lang(es) %{python3_sitelib}/%{pypi_name}/i18n/es/LC_MESSAGES/apprise.mo
%lang(fr) %{python3_sitelib}/%{pypi_name}/i18n/fr/LC_MESSAGES/apprise.mo
%lang(hi) %{python3_sitelib}/%{pypi_name}/i18n/hi/LC_MESSAGES/apprise.mo
%lang(id) %{python3_sitelib}/%{pypi_name}/i18n/id/LC_MESSAGES/apprise.mo
%lang(it) %{python3_sitelib}/%{pypi_name}/i18n/it/LC_MESSAGES/apprise.mo
%lang(ja) %{python3_sitelib}/%{pypi_name}/i18n/ja/LC_MESSAGES/apprise.mo
%lang(ko) %{python3_sitelib}/%{pypi_name}/i18n/ko/LC_MESSAGES/apprise.mo
%lang(ms) %{python3_sitelib}/%{pypi_name}/i18n/ms/LC_MESSAGES/apprise.mo
%lang(nl) %{python3_sitelib}/%{pypi_name}/i18n/nl/LC_MESSAGES/apprise.mo
%lang(pl) %{python3_sitelib}/%{pypi_name}/i18n/pl/LC_MESSAGES/apprise.mo
%lang(pt) %{python3_sitelib}/%{pypi_name}/i18n/pt/LC_MESSAGES/apprise.mo
%lang(ru) %{python3_sitelib}/%{pypi_name}/i18n/ru/LC_MESSAGES/apprise.mo
%lang(th) %{python3_sitelib}/%{pypi_name}/i18n/th/LC_MESSAGES/apprise.mo
%lang(tl) %{python3_sitelib}/%{pypi_name}/i18n/tl/LC_MESSAGES/apprise.mo
%lang(tr) %{python3_sitelib}/%{pypi_name}/i18n/tr/LC_MESSAGES/apprise.mo
%lang(ur) %{python3_sitelib}/%{pypi_name}/i18n/ur/LC_MESSAGES/apprise.mo
%lang(vi) %{python3_sitelib}/%{pypi_name}/i18n/vi/LC_MESSAGES/apprise.mo
%lang(zh) %{python3_sitelib}/%{pypi_name}/i18n/zh/LC_MESSAGES/apprise.mo
%endif

%files -n %{pypi_name}
%{_bindir}/%{pypi_name}
%{_mandir}/man1/%{pypi_name}.1*
%{python3_sitelib}/%{pypi_name}/cli.py
%{python3_sitelib}/%{pypi_name}/__pycache__/cli*.py?

%changelog
* Sat Jan  2 2027 Chris Caron <lead2gold@gmail.com> - 2.5.1-1
- Updated to v2.5.1

* Wed Dec 30 2026 Chris Caron <lead2gold@gmail.com> - 2.5.0-1
- Updated to v2.5.0

* Sat Dec  5 2026 Chris Caron <lead2gold@gmail.com> - 2.4.0-1
- Updated to v2.4.0

* Fri Nov 20 2026 Chris Caron <lead2gold@gmail.com> - 2.3.0-1
- Updated to v2.3.0

* Sat Nov  7 2026 Chris Caron <lead2gold@gmail.com> - 2.2.0-1
- Updated to v2.2.0

* Sat Oct 24 2026 Chris Caron <lead2gold@gmail.com> - 2.1.0-1
- Updated to v2.1.0

* Sat Oct  3 2026 Chris Caron <lead2gold@gmail.com> - 2.0.1-1
- Updated to v2.0.1

* Sat Sep 26 2026 Chris Caron <lead2gold@gmail.com> - 2.0.0-1
- Updated to major release of v2.0.0

* Sun Aug 30 2026 Chris Caron <lead2gold@gmail.com> - 1.13.1-1
- Updated to v1.13.1

* Thu Aug 20 2026 Chris Caron <lead2gold@gmail.com> - 1.13.0-1
- Updated to v1.13.0

* Thu Jul 16 2026 Fedora Release Engineering <releng@fedoraproject.org> - 1.12.0-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_45_Mass_Rebuild

* Sat Jul  4 2026 Chris Caron <lead2gold@gmail.com> - 1.12.0-1
- Updated to v1.12.0

* Thu Jun 04 2026 Python Maint <python-maint@redhat.com> - 1.11.0-2
- Rebuilt for Python 3.15

* Fri May 29 2026 Chris Caron <lead2gold@gmail.com> - 1.11.0-1
- Updated to v1.11.0

* Sun Apr 26 2026 Chris Caron <lead2gold@gmail.com> - 1.10.0-1
- Updated to v1.10.0

* Sat Mar 21 2026 Chris Caron <lead2gold@gmail.com> - 1.9.9-1
- Updated to v1.9.9

* Sun Mar  8 2026 Chris Caron <lead2gold@gmail.com> - 1.9.8-1
- Updated to v1.9.8

* Tue Jan 20 2026 Chris Caron <lead2gold@gmail.com> - 1.9.7-1
- Updated to v1.9.7

* Sun Jan 18 2026 Benjamin A. Beasley <code@musicinmybrain.net> - 1.9.6-3
- Remove unnecessary pytest-runner, pytest-cov dependencies

* Sat Jan 17 2026 Fedora Release Engineering <releng@fedoraproject.org> - 1.9.6-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_44_Mass_Rebuild

* Sun Dec  7 2025 Chris Caron <lead2gold@gmail.com> - 1.9.6-1
- Updated to v1.9.6

* Tue Sep 30 2025 Chris Caron <lead2gold@gmail.com> - 1.9.5-1
- Updated to v1.9.5

* Fri Sep 19 2025 Python Maint <python-maint@redhat.com> - 1.9.4-4
- Rebuilt for Python 3.14.0rc3 bytecode

* Sat Aug 16 2025 Chris Caron <lead2gold@gmail.com> - 1.9.4-3
- Spec file modernization BZ2377453
- Translation files patch added to allow v1.9.4 to build corectly

* Fri Aug 15 2025 Python Maint <python-maint@redhat.com> - 1.9.4-2
- Rebuilt for Python 3.14.0rc2 bytecode

* Sat Aug  2 2025 Chris Caron <lead2gold@gmail.com> - 1.9.4
- Updated to v1.9.4

* Sun Mar 30 2025 Chris Caron <lead2gold@gmail.com> - 1.9.3
- Updated to v1.9.3

* Sat Jan 18 2025 Fedora Release Engineering <releng@fedoraproject.org> - 1.9.1-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_42_Mass_Rebuild

* Wed Jan  8 2025 Chris Caron <lead2gold@gmail.com> - 1.9.2
- Updated to v1.9.2

* Tue Dec 17 2024 Chris Caron <lead2gold@gmail.com> - 1.9.1
- Updated to v1.9.1

* Mon Sep  2 2024 Chris Caron <lead2gold@gmail.com> - 1.9.0
- Updated to v1.9.0

* Thu Jul 25 2024 Chris Caron <lead2gold@gmail.com> - 1.8.1
- Updated to v1.8.1

* Fri Jul 19 2024 Fedora Release Engineering <releng@fedoraproject.org> - 1.8.0-3
- Rebuilt for https://fedoraproject.org/wiki/Fedora_41_Mass_Rebuild

* Fri Jun 07 2024 Python Maint <python-maint@redhat.com> - 1.8.0-2
- Rebuilt for Python 3.13

* Sat May 11 2024 Chris Caron <lead2gold@gmail.com> - 1.8.0
- Updated to v1.8.0

* Sat Apr 13 2024 Chris Caron <lead2gold@gmail.com> - 1.7.6
- Updated to v1.7.6

* Sat Mar 30 2024 Chris Caron <lead2gold@gmail.com> - 1.7.5
- Updated to v1.7.5

* Sat Mar  9 2024 Chris Caron <lead2gold@gmail.com> - 1.7.4
- Updated to v1.7.4

* Sun Mar  3 2024 Chris Caron <lead2gold@gmail.com> - 1.7.3
- Updated to v1.7.3

* Sat Jan 27 2024 Chris Caron <lead2gold@gmail.com> - 1.7.2
- Updated to v1.7.2

* Fri Jan 26 2024 Fedora Release Engineering <releng@fedoraproject.org> - 1.6.0-3
- Rebuilt for https://fedoraproject.org/wiki/Fedora_40_Mass_Rebuild

* Sun Jan 21 2024 Fedora Release Engineering <releng@fedoraproject.org> - 1.6.0-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_40_Mass_Rebuild

* Sun Oct 15 2023 Chris Caron <lead2gold@gmail.com> - 1.6.0
- Updated to v1.6.0

* Sun Aug 27 2023 Chris Caron <lead2gold@gmail.com> - 1.5.0
- Updated to v1.5.0
- apprise-fedora-rpm-testcase-handling.patch added for test handling

* Fri Jul 21 2023 Fedora Release Engineering <releng@fedoraproject.org> - 1.4.5-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_39_Mass_Rebuild

* Thu Jul  6 2023 Chris Caron <lead2gold@gmail.com> - 1.4.5
- Updated to v1.4.5

* Wed Jun 14 2023 Python Maint <python-maint@redhat.com> - 1.4.0-2
- Rebuilt for Python 3.12

* Mon May 15 2023 Chris Caron <lead2gold@gmail.com> - 1.4.0
- Updated to v1.4.0

* Wed Feb 22 2023 Chris Caron <lead2gold@gmail.com> - 1.3.0
- Updated to v1.3.0

* Fri Jan 20 2023 Fedora Release Engineering <releng@fedoraproject.org> - 1.2.1-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_38_Mass_Rebuild

* Wed Dec 28 2022 Chris Caron <lead2gold@gmail.com> - 1.2.1-1
- Updated to v1.2.1

* Tue Nov 15 2022 Chris Caron <lead2gold@gmail.com> - 1.2.0-1
- Updated to v1.2.0

* Sat Oct  8 2022 Chris Caron <lead2gold@gmail.com> - 1.1.0-1
- Updated to v1.1.0

* Fri Oct  7 2022 Chris Caron <lead2gold@gmail.com> - 1.0.0-3
- Python 2 Support dropped

* Wed Aug 31 2022 Chris Caron <lead2gold@gmail.com> - 1.0.0-2
- Rebuilt for RHEL9 Support

* Sat Aug  6 2022 Chris Caron <lead2gold@gmail.com> - 1.0.0-1
- Updated to v1.0.0

* Fri Jul 22 2022 Fedora Release Engineering <releng@fedoraproject.org> - 0.9.9-3
- Rebuilt for https://fedoraproject.org/wiki/Fedora_37_Mass_Rebuild

* Wed Jun 15 2022 Python Maint <python-maint@redhat.com> - 0.9.9-2
- Rebuilt for Python 3.11

* Thu Jun  2 2022 Chris Caron <lead2gold@gmail.com> - 0.9.9-1
- Updated to v0.9.9

* Thu Apr 28 2022 Chris Caron <lead2gold@gmail.com> - 0.9.8.3-1
- Updated to v0.9.8.3

* Sat Apr 23 2022 Chris Caron <lead2gold@gmail.com> - 0.9.8.2-1
- Updated to v0.9.8.2

* Tue Apr 19 2022 Chris Caron <lead2gold@gmail.com> - 0.9.8.1-1
- Updated to v0.9.8.1

* Mon Apr 18 2022 Chris Caron <lead2gold@gmail.com> - 0.9.8-1
- Updated to v0.9.8

* Wed Feb  2 2022 Chris Caron <lead2gold@gmail.com> - 0.9.7-1
- Updated to v0.9.7

* Wed Dec  1 2021 Chris Caron <lead2gold@gmail.com> - 0.9.6-1
- Updated to v0.9.6

* Sat Sep 18 2021 Chris Caron <lead2gold@gmail.com> - 0.9.5.1-2
- Updated to v0.9.5.1

* Sat Sep 18 2021 Chris Caron <lead2gold@gmail.com> - 0.9.5-1
- Updated to v0.9.5

* Wed Aug 11 2021 Chris Caron <lead2gold@gmail.com> - 0.9.4-1
- Updated to v0.9.4

* Fri Jul 23 2021 Fedora Release Engineering <releng@fedoraproject.org> - 0.9.3-3
- Rebuilt for https://fedoraproject.org/wiki/Fedora_35_Mass_Rebuild

* Fri Jun 04 2021 Python Maint <python-maint@redhat.com> - 0.9.3-2
- Rebuilt for Python 3.10

* Sun May 16 2021 Chris Caron <lead2gold@gmail.com> - 0.9.3-1
- Updated to v0.9.3

* Sun May  2 2021 Chris Caron <lead2gold@gmail.com> - 0.9.2-1
- Updated to v0.9.2

* Tue Feb 23 2021 Chris Caron <lead2gold@gmail.com> - 0.9.1-2
- Added missing cryptography dependency

* Tue Feb 23 2021 Chris Caron <lead2gold@gmail.com> - 0.9.1-1
- Updated to v0.9.1

-* Wed Jan 27 2021 Fedora Release Engineering <releng@fedoraproject.org> - 0.9.0-3
-- Rebuilt for https://fedoraproject.org/wiki/Fedora_34_Mass_Rebuild

* Thu Jan 14 2021 Chris Caron <lead2gold@gmail.com> - 0.9.0-2
- Fixed unit tests

* Wed Dec 30 2020 Chris Caron <lead2gold@gmail.com> - 0.9.0-1
- Updated to v0.9.0

* Sun Oct  4 2020 Chris Caron <lead2gold@gmail.com> - 0.8.9-1
- Updated to v0.8.9

* Wed Sep  2 2020 Chris Caron <lead2gold@gmail.com> - 0.8.8-1
- Updated to v0.8.8

* Thu Aug 13 2020 Chris Caron <lead2gold@gmail.com> - 0.8.7-1
- Updated to v0.8.7

* Mon Aug 03 2020 Chris Caron <lead2gold@gmail.com> - 0.8.6-4
- Updated SPEC so Fedora 33 Mass Rebuild would pass

* Sat Aug 01 2020 Fedora Release Engineering <releng@fedoraproject.org> - 0.8.6-3
- Second attempt - Rebuilt for
  https://fedoraproject.org/wiki/Fedora_33_Mass_Rebuild

* Tue Jul 28 2020 Fedora Release Engineering <releng@fedoraproject.org> - 0.8.6-2
- Rebuilt for https://fedoraproject.org/wiki/Fedora_33_Mass_Rebuild

* Sat Jun 13 2020 Chris Caron <lead2gold@gmail.com> - 0.8.6-1
- Updated to v0.8.6

* Tue May 26 2020 Miro Hrončok <mhroncok@redhat.com> - 0.8.5-2
- Rebuilt for Python 3.9

* Mon Mar 30 2020 Chris Caron <lead2gold@gmail.com> - 0.8.5-1
- Updated to v0.8.5

* Sat Feb  1 2020 Chris Caron <lead2gold@gmail.com> - 0.8.4-1
- Updated to v0.8.4

* Sun Jan 12 2020 Chris Caron <lead2gold@gmail.com> - 0.8.3-1
- Updated to v0.8.3

* Mon Nov 25 2019 Chris Caron <lead2gold@gmail.com> - 0.8.2-1
- Updated to v0.8.2

* Sun Oct 13 2019 Chris Caron <lead2gold@gmail.com> - 0.8.1-1
- Updated to v0.8.1

* Fri Sep 20 2019 Chris Caron <lead2gold@gmail.com> - 0.8.0-1
- Updated to v0.8.0

* Fri Jul 19 2019 Chris Caron <lead2gold@gmail.com> - 0.7.9-1
- Updated to v0.7.9

* Thu Jun  6 2019 Chris Caron <lead2gold@gmail.com> - 0.7.8-1
- Updated to v0.7.8

* Fri May 31 2019 Chris Caron <lead2gold@gmail.com> - 0.7.7-1
- Updated to v0.7.7

* Tue Apr 16 2019 Chris Caron <lead2gold@gmail.com> - 0.7.6-1
- Updated to v0.7.6

* Sun Apr  7 2019 Chris Caron <lead2gold@gmail.com> - 0.7.5-1
- Updated to v0.7.5

* Sun Mar 10 2019 Chris Caron <lead2gold@gmail.com> - 0.7.4-1
- Updated to v0.7.4
- Fedora review process added a man page, spec restructuring and 2 patch files
  to accommodate some valid points brought forth. These have already been pushed
  upstream and will be removed on the next version.

* Fri Feb 22 2019 Chris Caron <lead2gold@gmail.com> - 0.7.3-1
- Updated to v0.7.3
- Added Python 3 build support

* Sun Sep  9 2018 Chris Caron <lead2gold@gmail.com> - 0.5.0-1
- Updated to v0.5.0

* Sun Mar 11 2018 Chris Caron <lead2gold@gmail.com> - 0.0.8-1
- Initial Release
