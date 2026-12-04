# SPDX-License-Identifier: GPL-3.0-only
Name: flydigi-linux
Version: %{release_version}
Release: 1
Summary: Flydigi controller configuration for Linux
License: GPL-3.0-only
URL: https://github.com/AksharLeo/Flydigi-Linux
BuildArch: noarch
Requires: python3 >= 3.11
Requires: python3-gobject
Requires: python3-cairo
Requires: python3-evdev
Requires: gobject-introspection
Requires: gtk4 >= 4.8
Requires: libusb1
Requires: systemd-udev
Requires: ca-certificates
Obsoletes: flydigi-config < %{version}-%{release}

%description
Configure profiles, button assignments, gyro and vibration for the Flydigi
Direwolf 4 over a USB cable or the 2.4 GHz receiver in XInput mode.

%install
/usr/bin/python3 "%{project_root}/packaging/native/stage.py" "%{project_root}" "%{buildroot}" "%{version}"
install -d "%{buildroot}%{_licensedir}/%{name}"
mv "%{buildroot}%{_docdir}/%{name}/LICENSE" "%{buildroot}%{_licensedir}/%{name}/LICENSE"

%post
if [ -S /run/udev/control ]; then
    udevadm control --reload-rules || :
fi

%postun
if [ -S /run/udev/control ]; then
    udevadm control --reload-rules || :
fi

%files
%license %{_licensedir}/%{name}/LICENSE
%doc %{_docdir}/%{name}/README.md
%doc %{_docdir}/%{name}/CREDITS.md
%doc %{_docdir}/%{name}/CONTRIBUTING.md
%doc %{_docdir}/%{name}/RESEARCH.md
%doc %{_docdir}/%{name}/docs/
%{_bindir}/flydigi-linux
%{_datadir}/flydigi-linux/
%{_datadir}/applications/org.flydigiconfig.FlydigiConfig.desktop
%{_datadir}/icons/hicolor/scalable/apps/flydigi-linux.svg
/usr/lib/udev/rules.d/70-direwolf-station.rules
