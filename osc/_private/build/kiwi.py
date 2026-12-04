import os
import re
import sys
from xml.etree import ElementTree as ET

from ...util.xml import xml_parse


def get_kiwipath_from_buildinfo(bi, prj, repo):
    # If the project does not have a path defined we need to get the config
    # via the repositories in the kiwi file. Unfortunately the buildinfo
    # does not include a hint if this is the case, so we rely on a heuristic
    # here: if the path list contains our own repo, it probably does not
    # come from the kiwi file and thus a path is defined in the config.
    # It is unlikely that our own repo is included in the kiwi file, as it
    # contains no packages.
    myprp = prj + '/' + repo
    if myprp in bi.pathes:
        return None
    kiwipath = bi.pathes
    kiwipath.insert(0, myprp)
    return kiwipath


def expand_obsrepositories(build_descr, bi, buildargs):
    """
    Expand ``obsrepositories:/`` references in a kiwi recipe into local
    repository directories (see the ``repos/`` tree prepared beforehand).

    Appends the required arguments to ``buildargs`` and returns the
    (possibly rewritten) path of the kiwi recipe.
    """
    # Is a obsrepositories tag used?
    try:
        tree = xml_parse(build_descr)
    except Exception:
        print('could not parse the kiwi file:', file=sys.stderr)
        print(open(build_descr).read(), file=sys.stderr)
        sys.exit(1)
    root = tree.getroot()

    # product
    if root.find('instsource'):
        # leads to unsigned media, but avoids build failure
        buildargs.append('--signdummy')

    for xml in root.findall('instsource'):
        found_obsrepositories = 0
        for node in xml.findall('instrepo'):
            if node and node.find('source').get('path') == 'obsrepositories:/':
                for path in bi.pathes:
                    found_obsrepositories += 1
                    new_node = ET.SubElement(xml, 'instrepo')
                    new_node.set('name', node.get('name') + "_" + str(found_obsrepositories))
                    new_node.set('priority', node.get('priority'))
                    new_node.set('local', 'true')
                    new_source_node = ET.SubElement(new_node, 'source')
                    new_source_node.set('path', "obs://" + path)
                xml.remove(node)

        if found_obsrepositories > 0:
            build_descr = os.getcwd() + '/_service:osc_obsrepositories:' + build_descr.rsplit('/', 1)[-1]
            tree.write(open(build_descr, 'wb'))

    # appliance
    expand_obsrepos = None
    for xml in root.findall('repository'):
        if xml.find('source').get('path') == 'obsrepositories:/':
            expand_obsrepos = True
    if expand_obsrepos:
        buildargs.append('--kiwi-parameter')
        buildargs.append('--ignore-repos')
        for xml in root.findall('repository'):
            if xml.find('source').get('path') == 'obsrepositories:/':
                for path in bi.pathes:
                    if not os.path.isdir("repos/" + path):
                        continue
                    buildargs.append('--kiwi-parameter')
                    buildargs.append('--add-repo')
                    buildargs.append('--kiwi-parameter')
                    buildargs.append("dir://./repos/" + path)
                    buildargs.append('--kiwi-parameter')
                    buildargs.append('--add-repotype')
                    buildargs.append('--kiwi-parameter')
                    buildargs.append('rpm-md')
                    if xml.get('priority'):
                        buildargs.append('--kiwi-parameter')
                        buildargs.append('--add-repoprio=' + xml.get('priority'))
            else:
                m = re.match(r"obs://[^/]+/([^/]+)/(\S+)", xml.find('source').get('path'))
                if not m:
                    # short path without obs instance name
                    m = re.match(r"obs://([^/]+)/(.+)", xml.find('source').get('path'))
                project = m.group(1).replace(":", ":/")
                repo = m.group(2)
                buildargs.append('--kiwi-parameter')
                buildargs.append('--add-repo')
                buildargs.append('--kiwi-parameter')
                buildargs.append("dir://./repos/" + project + "/" + repo)
                buildargs.append('--kiwi-parameter')
                buildargs.append('--add-repotype')
                buildargs.append('--kiwi-parameter')
                buildargs.append('rpm-md')
                if xml.get('priority'):
                    buildargs.append('--kiwi-parameter')
                    buildargs.append('--add-repopriority=' + xml.get('priority'))

    return build_descr
