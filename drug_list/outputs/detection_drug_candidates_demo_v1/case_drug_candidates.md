# Detection-to-Drug Candidate Report

- Source: example detector patient-summary table (source table omitted from public backup)
- Query context: site=`lower respiratory tract`, infection_type=`HAP`, resistance=``
- Section A is guideline-derived. Section B is local AST candidate space and is not clinically reviewed.

## 8.12 1,2,4/肺炎克雷伯菌 大肠埃希菌

- Detector Top2: kpn, aba
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 1,2,4/肺炎克雷伯菌 痰潘多拉菌

- Detector Top2: aba, kpn
- 1. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 1,2,4/鲍曼不动杆菌

- Detector Top2: aba, eae
- 1. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `eae` -> Enterobacter aerogenes (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Cefoperazone 100.0% (1.0/1), Ceftazidime 100.0% (1.0/1), Ceftriaxone 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 11,12/肺炎克雷伯菌 纹带棒状杆菌

- Detector Top2: kpn, aba
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 11,12/鲍曼不动杆菌

- Detector Top2: kpn, aba
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 14,15/肺炎克雷伯菌 铜绿假单胞菌

- Detector Top2: kpn, sau
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `sau` -> Staphylococcus aureus (exact_pathogen)
  - Section A: Vancomycin, Linezolid, Teicoplanin, Cefotaxime, Ceftriaxone
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Ceftaroline 100.0% (5.0/5), Ertapenem 100.0% (1.0/1), Imipenem 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 14,15/铜绿假单胞菌

- Detector Top2: kpn, ecoil
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `ecoil` -> Escherichia coli (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Imipenem 100.0% (5.0/5), Tetracycline 100.0% (1.0/1), Tigecycline 100.0% (1.0/1), Piperacillin 90.0% (4.5/5), Tazobactam 87.5% (3.5/4)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 5,6,7/金黄色葡萄球菌-used

- Detector Top2: sau, kpn
- 1. `sau` -> Staphylococcus aureus (exact_pathogen)
  - Section A: Vancomycin, Linezolid, Teicoplanin, Cefotaxime, Ceftriaxone
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Ceftaroline 100.0% (5.0/5), Ertapenem 100.0% (1.0/1), Imipenem 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 5,6,7/金黄色葡萄球菌2

- Detector Top2: sau, kpn
- 1. `sau` -> Staphylococcus aureus (exact_pathogen)
  - Section A: Vancomycin, Linezolid, Teicoplanin, Cefotaxime, Ceftriaxone
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Ceftaroline 100.0% (5.0/5), Ertapenem 100.0% (1.0/1), Imipenem 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 5,6,7/阴沟 纹带

- Detector Top2: aba, kpn
- 1. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.12 8,9,10/肺炎克雷伯菌 大肠埃希菌

- Detector Top2: kpn, ecoil
- 1. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `ecoil` -> Escherichia coli (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Imipenem 100.0% (5.0/5), Tetracycline 100.0% (1.0/1), Tigecycline 100.0% (1.0/1), Piperacillin 90.0% (4.5/5), Tazobactam 87.5% (3.5/4)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.21 4,5,6,7/肺炎克雷伯菌

- Detector Top2: aba, kpn
- 1. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.21 4,5,6,7/金黄色葡萄球菌

- Detector Top2: sau, kpn
- 1. `sau` -> Staphylococcus aureus (exact_pathogen)
  - Section A: Vancomycin, Linezolid, Teicoplanin, Cefotaxime, Ceftriaxone
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Ceftaroline 100.0% (5.0/5), Ertapenem 100.0% (1.0/1), Imipenem 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.21 4,5,6,7/铜绿假单胞菌

- Detector Top2: aju, kpn
- 1. `aju` -> Acinetobacter junii (broad_match)
  - Section B AST: Cefepime 100.0% (1.0/1), Cefotaxime 100.0% (1.0/1), Ceftazidime 100.0% (1.0/1), Ceftriaxone 100.0% (1.0/1), Ciprofloxacin 100.0% (1.0/1)
  - Warning: Guideline broad_match suppressed because it is too nonspecific for physician-facing default output.
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.21 4,5,6,7/鲍曼不动杆菌

- Detector Top2: aba, kpn
- 1. `aba` -> Acinetobacter baumannii (exact_pathogen)
  - Section A: Colistin, Polymyxin B
  - Section B AST: Amoxicillin 100.0% (1.0/1), Clavulanic acid 100.0% (1.0/1), Ertapenem 100.0% (1.0/1), Amikacin 71.4% (5.0/7), Minocycline 64.3% (4.5/7)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.

## 8.21 8,9/鲍曼不动杆菌 大肠埃希菌

- Detector Top2: sau, kpn
- 1. `sau` -> Staphylococcus aureus (exact_pathogen)
  - Section A: Vancomycin, Linezolid, Teicoplanin, Cefotaxime, Ceftriaxone
  - Section B AST: Amikacin 100.0% (1.0/1), Cefepime 100.0% (1.0/1), Ceftaroline 100.0% (5.0/5), Ertapenem 100.0% (1.0/1), Imipenem 100.0% (1.0/1)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
- 2. `kpn` -> Klebsiella pneumoniae (parent_taxon(Enterobacterales))
  - Section A: Ceftriaxone, Cefotaxime, Piperacillin+tazobactam, Meropenem, Metronidazole
  - Section B AST: Amikacin 100.0% (5.0/5), Amoxicillin 100.0% (5.0/5), Cefepime 100.0% (5.0/5), Cefoperazone 100.0% (5.0/5), Ceftazidime 100.0% (5.0/5)
  - Warning: Local AST candidates are unvalidated and are not treatment recommendations.
