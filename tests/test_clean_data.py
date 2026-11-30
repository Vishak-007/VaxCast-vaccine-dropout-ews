from clean_data import clean_district_name
from clean_data import drop_non_geographic_rows
import pandas as pd

def test_clean_district_name():
    assert clean_district_name("  new   York") == "NEW YORK"
    assert clean_district_name("  los   angeles.  ") == "LOS ANGELES"

def test_drop_non_geographic_rows():
    data = {
        'State_clean': ['ALL_INDIA', 'STATE1', 'STATE1', 'STATE2', 'STATE2'],
        'District_clean': ['DISTRICT1', 'STATE1', 'M/O DEFENCE', 'DISTRICT2', 'STATE2'],
        'fiscal_year': [2020, 2020, 2020, 2021, 2021]
    }
    df = pd.DataFrame(data)
    cleaned_df = drop_non_geographic_rows(df)
    
    assert cleaned_df.shape[0] == 1 
    assert all(cleaned_df['District_clean'] != 'M/O DEFENCE')
    assert all(cleaned_df['District_clean'] != 'STATE1')
    assert all(cleaned_df['State_clean'] != 'ALL_INDIA')



