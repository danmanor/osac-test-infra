#!/usr/bin/env bash
# component-not-deployed.sh <checkout> <containerfile> <image key>
#
# Exit 0 when the OSAC commit in <checkout> does not have this component: it has neither the Containerfile nor the
# top-level value of the image key in the umbrella chart. The caller then skips the image.
#
# The list of images comes from the workflow on osac's main branch, but the commit under test can be older: a pull
# request to a release branch, or one that is not rebased yet. A component that main got later cannot be built there,
# and the chart of that commit would reject its image value.
#
# Exit 1 in every other case, so that a wrong path or a moved Containerfile still fails the build: skipping it would
# test the published image instead of the commit.
set -euo pipefail

checkout=${1:?checkout is required}
containerfile=${2:?containerfile is required}
image_key=${3:?image key is required}
values="${checkout}/osac-installer/charts/osac/values.yaml"

[[ ! -e "${checkout}/${containerfile}" ]] || exit 1
# Another repository, or a commit without the chart: nothing to compare with.
[[ -f "${values}" ]] || exit 1
! grep -qE "^${image_key%%.*}:" "${values}" || exit 1

echo "::warning title=component skipped::${image_key} is not part of this OSAC commit (no ${containerfile}, no '${image_key%%.*}' in the chart values); its image is not built."
