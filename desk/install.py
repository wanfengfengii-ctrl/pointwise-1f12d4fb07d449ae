from wiring.change import checked_signature


class InstallConflict(ValueError):
    pass


def installation_confirmation(request):
    return {
        'kind': 'installation', 'show_id': request['show_id'], 'desk': request['desk'],
        'edition_id': request['edition_id'], 'input': request['input'], 'sequence': 0,
    }


def install_show(store, request, key):
    expected = {'kind', 'show_id', 'desk', 'edition_id', 'input', 'signature'}
    if set(request) != expected or any(not isinstance(value, str) or not value.strip()
                                      for value in request.values()):
        raise InstallConflict('invalid installation request')
    if request['kind'] != 'install-request' or not checked_signature(request, key):
        raise InstallConflict('installation request is not signed for this desk')
    if request['desk'] != store.desk or request['input'] == store.desk:
        raise InstallConflict('installation request does not match this desk')

    show_id = request['show_id']
    edition_id = request['edition_id']
    upstream = request['input']
    with store.transaction() as db:
        previous = store.get_installation(db, show_id)
        if previous is None:
            store.put_installation(db, show_id, edition_id, upstream)
        elif previous != (edition_id, upstream):
            raise InstallConflict('show was installed with different opening details')
        return installation_confirmation(request)
