# Binary package of a Hou_CyclesDelegate build for one Houdini major version.
# Built from an existing install tree by tools/make_rpm.sh (nothing is compiled here).
#   rpmbuild --define "hver 21" --define "hfs_dir /opt/hfs21.0" --define "src_tree <install/hfs21>" ...
%global _buildhost localhost
%global debug_package %{nil}
%global __os_install_post %{nil}
%global __requires_exclude ^lib.*\\.so.*$
%global __provides_exclude_from ^/opt/hou_cycles_delegate/.*$

Name:           hou-cycles-delegate-houdini%{hver}
Version:        %{pkg_version}
Release:        1
Summary:        Cycles render delegate (Hydra) for Houdini %{hver}
License:        Apache-2.0 AND BSD-3-Clause AND BSD-2-Clause
URL:            https://github.com/homeless3d/cycles-delegate
BuildArch:      x86_64
AutoReqProv:    no

%description
Hou_CyclesDelegate exposes the Cycles renderer as a Hydra render delegate for SideFX Houdini
%{hver}: pick "Cycles CPU" or "Cycles GPU" in the Solaris viewport or Render Settings, or render with
"husk --renderer HdHouCyclesPlugin" (or HdHouCyclesGPUPlugin). Renders on the CPU or on NVIDIA GPUs (%{gpu_backends}: an NVIDIA
driver is all they need; what the kernels were built with is in cycles/lib/BUILD_INFO.txt). Requires
Houdini %{hver} installed at %{hfs_dir}; the plugin links against its libraries.

%prep

%build

%install
rm -rf %{buildroot}
mkdir -p %{buildroot}/opt/hou_cycles_delegate/%{hver}
cp -a %{src_tree}/houdini %{buildroot}/opt/hou_cycles_delegate/%{hver}/
mkdir -p %{buildroot}/opt/hou_cycles_delegate/%{hver}/licenses
cp %{repo_dir}/LICENSE %{repo_dir}/NOTICE %{repo_dir}/THIRD_PARTY_NOTICES.md %{repo_dir}/licenses/THIRD_PARTY_LICENSE_TEXTS.txt %{buildroot}/opt/hou_cycles_delegate/%{hver}/licenses/
# Houdini package file pointing at the installed location (used by the symlink in %post)
mkdir -p %{buildroot}/opt/hou_cycles_delegate/%{hver}/packages
cat > %{buildroot}/opt/hou_cycles_delegate/%{hver}/packages/hou_cycles_delegate.json <<JSON
{
    "env": [
        { "HOU_CYCLES_DELEGATE_VERSION": "%{pkg_version}" },
        { "HOUDINI_PATH": "/opt/hou_cycles_delegate/%{hver}/houdini;&" }
    ]
}
JSON
rm -rf %{buildroot}/opt/hou_cycles_delegate/%{hver}/houdini/packages

%files
/opt/hou_cycles_delegate/%{hver}

%post
# Houdini reads $HFS/packages automatically; link there if Houdini is installed. Otherwise add
# /opt/hou_cycles_delegate/%{hver}/packages to HOUDINI_PACKAGE_DIR.
if [ -d %{hfs_dir}/packages ]; then
    ln -sf /opt/hou_cycles_delegate/%{hver}/packages/hou_cycles_delegate.json \
        %{hfs_dir}/packages/hou_cycles_delegate.json
else
    echo "Houdini %{hver} not found at %{hfs_dir}: set HOUDINI_PACKAGE_DIR=/opt/hou_cycles_delegate/%{hver}/packages"
fi

%preun
# $1 is the number of package versions left after this operation: 0 on removal, 1 on upgrade (the new
# version's %post then re-creates the link anyway). Only remove a link that points at this package.
if [ "$1" = 0 ] && [ -L %{hfs_dir}/packages/hou_cycles_delegate.json ] &&
   [ "$(readlink %{hfs_dir}/packages/hou_cycles_delegate.json)" = /opt/hou_cycles_delegate/%{hver}/packages/hou_cycles_delegate.json ]; then
    rm -f %{hfs_dir}/packages/hou_cycles_delegate.json
fi
exit 0

%changelog
* Mon Nov 09 2026 Hou_CyclesDelegate maintainers - %{pkg_version}-1
- See CHANGELOG.md in the repository
