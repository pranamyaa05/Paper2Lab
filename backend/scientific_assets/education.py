"""Version-locked educational overlays, not name-based anatomical segmentation."""
from .contracts import EducationalGroup

BRAIN_REFERENCE='https://openstax.org/books/anatomy-and-physiology-2e/pages/13-2-the-central-nervous-system'
APPROVED_BRAIN_HASHES={'ed8b2040d600f3cb66d7699b3db13ee43acc8bd61798e9aba5d32fda96f04121','944c6ee8a84c2d3b095651676f43a34075799f86a392ad98b2ae525cfbe7a48e'}
# These are curated source structure identifiers, not a runtime fuzzy classifier.
# Membership follows the cited anatomical definitions. Diencephalon and uncertain
# border structures are deliberately excluded from the three-region teaching view.
FRONTAL=['precentral_gyrus','superior_frontal_gyrus','middle_frontal_gyrus','inferior_frontal_gyrus_triangular_part','inferior_frontal_gyrus_opercular_part','gyrus_rectus_straight_gyrus','medial_orbital_gyrus','anterior_intermediate_orbital_gyrus','posterior_intermediate_orbital_gyrus','lateral_orbital_gyrus','paracentral_lobule_rostral_part','frontal_pole','frontomarginal_gyrus']
PARIETAL=['postcentral_gyrus','supraparietal_lobule','supramarginal_gyrus','angular_gyrus','precuneus','paracentral_lobule_caudal_part','parietal_operculum']
TEMPORAL=['superior_temporal_gyrus','middle_temporal_gyrus','inferior_temporal_gyrus','occipitotemporal_fusiform_gyrus_temporal_part','transverse_temporal_gyrus_Heschls_gyrus','planum_temporale','planum_polare','temporal_pole']
OCCIPITAL=['occipital_pole','cuneus','lateral_occipitotemporal_fusiform_gyrus_occipital_part','inferior_occipital_gyrus','superior_occipital_gyrus']
CEREBELLUM=['cerebellar_vermis','cerebellar_deep_nuclei','paravermis_of_cerebellum','lateral_hemisphere_of_cerebellum']
BRAINSTEM=['basilar_part_of_pons','pontine_tegmentum','pyramidal_part_of_medulla_oblongata','tegmentum_of_medulla_oblongata','inferior_olive','midbrain_tegmentum','red_nucleus','substantia_nigra','superior_colliculus','inferior_colliculus','cerebral_peduncle_crus_cerebri']
CEREBRAL_EXTRA=['white_matter_of_forebrain','corpus_callosum','cingulate_gyrus_rostral_anterior_part','cingulate_gyrus_caudal_posterior_part','long_insular_gyri','short_insular_gyri']

def enrich(asset):
    if asset.educational_groups:return asset
    if not asset.biology:return asset
    groups=[]
    if asset.biology.organ=='brain' and asset.sha256 in APPROVED_BRAIN_HASHES and asset.version=='2':
        source={name:c.mesh_id for c in asset.components for name in [c.label,*c.source_names]}
        definitions=[('cerebrum','Cerebrum',FRONTAL+PARIETAL+TEMPORAL+OCCIPITAL+CEREBRAL_EXTRA,['beginner'],'The large folded cerebral hemispheres. This overlay highlights the verified cortical and cerebral white-matter atlas parts; ungrouped deep structures remain separate.'),('cerebellum','Cerebellum',CEREBELLUM,['beginner','advanced'],'A smaller folded region behind and below the cerebrum; helps coordinate movement.'),('brainstem','Brainstem',BRAINSTEM,['beginner','advanced'],'Includes the midbrain, pons and medulla. Connects the brain with the spinal cord.'),('frontal','Frontal lobe',FRONTAL,['advanced'],'Front cerebral cortex, including the precentral gyrus.'),('parietal','Parietal lobe',PARIETAL,['advanced'],'Upper and rear cerebral cortex, including the postcentral gyrus.'),('temporal','Temporal lobe',TEMPORAL,['advanced'],'Cerebral cortex along the sides, including superior and middle temporal gyri.'),('occipital','Occipital lobe',OCCIPITAL,['advanced'],'Cerebral cortex at the back, including the cuneus and occipital gyri.')]
        for id,label,structures,modes,text in definitions:
            expected=['Allen_'+s+'_'+side for s in structures for side in ('L','R')];members=list(dict.fromkeys(source[n] for n in expected if n in source))
            if len(members)>=2:groups.append(EducationalGroup(id='edu_'+id,label=label,members=members,modes=modes,explanation=text,mapping_basis='Curated published regional membership of identified Allen/HRA structures, restricted to these reviewed file hashes and source version 2; actual node membership is checked. This is an educational overlay, not new independent segmentation.',reference_url=BRAIN_REFERENCE))
    elif asset.biology.organ=='lung' and asset.sha256=='695e020f1c133839706871ab696d5e63a69aecb7a4c758482186b4b86b4bfa23' and asset.version=='2':
        # Explicit reviewed mesh membership of this HRA female source, not fuzzy names.
        for id,label,indices,text in [('left_lung','Left lung',range(0,13),'The left lung tissue and hilum in this identified source.'),('right_lung','Right lung',range(13,27),'The right lung tissue and hilum in this identified source.'),('left_bronchi','Left bronchial tree',range(27,41),'Identified lobar and segmental airway branches; no source trachea is present.'),('right_bronchi','Right bronchial tree',range(41,56),'Identified lobar and segmental airway branches; no source trachea is present.')]:
            groups.append(EducationalGroup(id='edu_'+id,label=label,members=['SourcePart_'+str(i) for i in indices],modes=['beginner','advanced'],explanation=text,mapping_basis='Curated explicit membership of the identified HRA left/right tissue and airway meshes; locked to source version 2 and this GLB hash.',reference_url='https://openstax.org/books/anatomy-and-physiology-2e/pages/22-1-organs-and-structures-of-the-respiratory-system'))
    elif asset.biology.organ=='kidney' and asset.sha256=='c27c57b26f94126a915f6caba3c3112248ff14f07179c259ba18e855b78e603c' and asset.version=='2':
        for id,label,indices,modes,text in [('capsule','Kidney capsule',[3],['beginner','advanced'],'The outer covering of this right kidney.'),('cortex','Renal cortex',[0],['beginner','advanced'],'The outer region beneath the capsule.'),('hilum','Hilum',[2],['beginner','advanced'],'The medial entry and exit region; source vessels and ureter are unavailable.'),('pyramids','Renal pyramids',range(14,24),['advanced'],'Identified medullary pyramids.'),('papillae','Renal papillae',range(4,14),['advanced'],'Identified tips of the renal pyramids.'),('column','Renal column',[1],['advanced'],'Identified cortical tissue between pyramids.')]:
            groups.append(EducationalGroup(id='edu_'+id,label=label,members=['SourcePart_'+str(i) for i in indices],modes=modes,explanation=text,mapping_basis='Explicit identified HRA source structures and anatomical relationships, locked to source version 2 and this GLB hash.',reference_url='https://openstax.org/books/anatomy-and-physiology-2e/pages/25-3-gross-anatomy-of-the-kidney'))
    elif asset.id=='nih-hra-heart-male-v2' and asset.sha256=='b1237e7e765178e9357fd2ea7ccf19d55d0bf9ca55e187886635febe28244c70':
        for c in asset.components:
            if c.id in {'left_atrium','right_atrium','left_ventricle','right_ventricle','mitral_valve','tricuspid_valve','aortic_valve','pulmonary_valve'}:groups.append(EducationalGroup(id='edu_'+c.id,label=c.label,members=[c.mesh_id],modes=['beginner','advanced'],explanation=c.explanation,mapping_basis='Named chambers and valves in the reviewed HRA heart source; source hash locked.',reference_url=asset.source_url))
    asset.educational_groups=groups
    return asset
