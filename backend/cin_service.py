"""Synthetic fixtures only; never contacts MCA or certifies a company."""

FIXTURES = {
    'U12345TG2024PTC123457': ('TechNova Solutions', 'Active', '2024-01-15'),
    'U12345TG2024PTC123456': ('Example Demo Company', 'Active', '2024-02-15'),
    'U12345TG2024PTC123458': ('TechNova Solutions', 'Dormant', '2024-03-15'),
}

def demo_lookup(cin, company_name):
    result = FIXTURES.get(cin)
    lookup = 'Unavailable' if cin == 'U12345TG2024PTC123459' else 'Found' if result else 'Not found'
    name, status, date = result or (None, None, None)
    normalize = lambda value: ' '.join(value.split()).casefold()
    outcome = ('Unavailable' if lookup == 'Unavailable' else 'Not found' if not result else
               'Name mismatch' if normalize(name) != normalize(company_name) else
               'Review required' if status != 'Active' else 'Matched')
    return {'mode': 'DEMO', 'cin': cin, 'lookup': lookup, 'registryName': name,
            'registryStatus': status, 'registrationDate': date, 'result': outcome}
