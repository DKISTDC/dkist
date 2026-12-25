import pickle
from pathlib import Path

import dask.array as da
import numpy as np
import pytest
from numpy.testing import assert_allclose

from dkist.data.test import rootdir
from dkist.io.dask.loaders import AstropyFITSLoader
from dkist.io.dask.striped_array import FileManager, StripedExternalArray, StripedExternalArrayView

eitdir = Path(rootdir) / "EIT"


@pytest.fixture
def file_manager(eit_dataset):
    """
    A file manager
    """
    return eit_dataset.files._fm


@pytest.fixture
def loader_array(file_manager):
    """
    An array of external array references.
    """
    return file_manager._striped_external_array.loader_array


def test_load_and_slicing(file_manager, loader_array):
    ext_shape = np.array(loader_array, dtype=object).shape
    assert file_manager._striped_external_array.loader_array.shape == ext_shape
    assert file_manager.output_shape == (*list(ext_shape), 128, 128)

    array = file_manager._generate_array().compute()
    assert isinstance(array, np.ndarray)
    # Validate the data is actually loaded from the FITS
    assert not np.isnan(array).all()

    sliced_manager = file_manager[5:8]
    ext_shape = np.array(loader_array[5:8], dtype=object).shape
    assert sliced_manager._striped_external_array.loader_array.shape == ext_shape
    assert sliced_manager.output_shape == (*list(ext_shape), 128, 128)


def test_filenames(file_manager, loader_array):
    assert len(file_manager.filenames) == len(loader_array)
    assert (file_manager.filenames == file_manager._striped_external_array.fileuri_array.flatten()).all()


def test_dask(file_manager, loader_array):
    ext_shape = np.array(loader_array, dtype=object).shape
    assert file_manager._striped_external_array.loader_array.shape == ext_shape
    assert file_manager.output_shape == (*list(ext_shape), 128, 128)

    assert isinstance(file_manager._generate_array(), da.Array)
    assert_allclose(file_manager._generate_array(), np.array(file_manager._generate_array()))


def test_collection_getitem(tmpdir, file_manager):
    assert isinstance(file_manager._striped_external_array, StripedExternalArray)
    assert isinstance(file_manager[0], FileManager)
    assert isinstance(file_manager[0]._striped_external_array, StripedExternalArrayView)
    assert isinstance(file_manager[1], FileManager)
    assert isinstance(file_manager[1]._striped_external_array, StripedExternalArrayView)
    assert len(file_manager[0]._striped_external_array) == len(file_manager[1]._striped_external_array) == 1


def test_nested_slice_unwraps(tmpdir, file_manager):
    assert isinstance(file_manager._striped_external_array, StripedExternalArray)
    s_fm = file_manager[0:3]
    assert isinstance(s_fm, FileManager)
    assert isinstance(s_fm._striped_external_array, StripedExternalArrayView)
    assert isinstance(s_fm._striped_external_array.parent, StripedExternalArray)
    assert isinstance(s_fm[0], FileManager)
    assert isinstance(s_fm[0]._striped_external_array, StripedExternalArrayView)
    assert isinstance(s_fm[0]._striped_external_array.parent, StripedExternalArray)
    assert len(file_manager[0]._striped_external_array) == len(s_fm[0]._striped_external_array) == 1
    assert str(file_manager[0].fileuri_array) == str(s_fm[0].fileuri_array) == "efz20040301.000010_s.fits"


def test_nested_slice_flattens_2d(tmp_path):
    # A 2-D (4, 20) file manager so the flatten loop in __init__ combines
    # across more than one axis, unlike the 1-D EIT fixture.
    fileuris = np.array([f"file_{i:03d}.fits" for i in range(80)]).reshape(4, 20)
    fm = FileManager.from_parts(
        fileuris,
        0,
        float,
        (50, 128),
        loader=AstropyFITSLoader,
        basepath=str(tmp_path),
    )

    # [0:2][0]: both parent axes are slices, so the flatten loop combines
    # across two slice axes. Equals the direct slice fm[0].
    nested = fm[0:2][0]
    assert np.array_equal(nested.fileuri_array, fm[0].fileuri_array)
    assert isinstance(nested._striped_external_array.parent, StripedExternalArray)

    # [0][0:2]: the parent has an int axis (passed through) and a slice axis
    # (combined). Equals the direct slice fm[0, 0:2].
    nested2 = fm[0][0:2]
    assert np.array_equal(nested2.fileuri_array, fm[0, 0:2].fileuri_array)
    assert isinstance(nested2._striped_external_array.parent, StripedExternalArray)


def test_basepath_change(file_manager):
    file_manager.basepath = None
    array = file_manager._generate_array()
    assert np.isnan(array).all()
    file_manager.basepath = eitdir
    assert not np.isnan(array).any()


def test_sliced_basepath_change(file_manager):
    file_manager.basepath = None
    array = file_manager._generate_array()
    assert np.isnan(array).all()

    sub_array = array[3:4]
    file_manager.basepath = eitdir
    assert not np.isnan(sub_array).any()
    assert not np.isnan(array).any()


def test_file_manager_cube_slice(eit_dataset):
    """
    Slice the cube and then see that the file manager is a new instance sharing the same base path.
    """
    ds = eit_dataset
    assert ds.files is not None

    sds = ds[5:7]

    # Check that we haven't made a copy
    assert ds.files is not sds.files

    # Assert that we have copied the value of basepath
    assert ds.files.basepath == sds.files.basepath

    sds = ds[0]

    # Check that we haven't made a copy
    assert ds.files is not sds.files

    # Assert that we have copied the value of basepath
    assert ds.files.basepath == sds.files.basepath

    # TODO: Decide on the desired behaviour here.
    ## Running sds.download() here would affect the parent cubes data, because
    ## the base paths are the same.

    # If we set a new basepath on the parent cube the sub-cube shouldn't update
    # ds.files.basepath = "test1"
    # assert ds.files.basepath != sds.files.basepath

    ## Running ds.download() or sds.download() here wouldn't affect the other
    ## one now as the base paths have diverged.

    # Correspondingly changing the base path on the sub cube shouldn't change the parent cube
    # sds.files.basepath = "test2"
    # assert ds.files.basepath == Path("test1")


def test_file_manager_direct_slice(eit_dataset):
    """
    Assert that slicing the file_manager directly doesn't create a copy.
    """
    ds = eit_dataset
    assert ds.files is not None

    sub_file = ds.files[5]

    # Demonstrate that any operation on a directly sliced file manager also
    # affect the parent object.
    assert sub_file.basepath == ds.files.basepath

    ds.files.basepath = "test1"
    assert sub_file.basepath == ds.files.basepath

    sub_file.basepath = "test2"
    assert sub_file.basepath == ds.files.basepath


def test_generated_arrays_have_unique_names(file_manager):
    # Dask identifies arrays by their name, so arrays wrapping different files
    # must not share a name: if they do, combining them into a single graph
    # (e.g. stacking two tiles of a mosaic) silently uses one array's file
    # loading tasks for both.
    array1 = file_manager[0]._generate_array()
    array2 = file_manager[1]._generate_array()
    assert array1.name != array2.name

    stacked = da.stack([array1, array2]).compute()
    assert not np.allclose(stacked[0], stacked[1])


def test_reprs(file_manager):
    assert str(len(file_manager)) in repr(file_manager)
    assert str(file_manager.shape) in repr(file_manager)

    sea = file_manager._striped_external_array
    assert str(len(sea)) in repr(sea)
    assert str(sea.shape) in repr(sea)

    sliced_file_manager = file_manager[4:6]
    sliced_sea = sliced_file_manager._striped_external_array
    assert str(len(sliced_sea)) in repr(sliced_sea)
    assert str(sliced_sea.shape) in repr(sliced_sea)
    assert str(sea) in repr(sliced_sea)


@pytest.mark.accept_cli_dataset
def test_file_manager_slice_slice(large_visp_dataset):
    stokesI = large_visp_dataset[0]

    scan = stokesI[..., 0]
    assert len(scan.files) == len(stokesI.files) == 20
    assert scan.files._fm.output_shape == stokesI.files._fm.output_shape
    assert (
        scan.files._fm._striped_external_array.loader_array.shape
        == stokesI.files._fm._striped_external_array.loader_array.shape
    )
    assert (
        scan.files._fm._striped_external_array.loader_array.shape
        != large_visp_dataset.files._fm._striped_external_array.loader_array.shape
    )

    line = scan[..., 0]
    assert len(line.files) == len(stokesI.files) == 20
    assert line.files._fm.output_shape == stokesI.files._fm.output_shape
    assert (
        line.files._fm._striped_external_array.loader_array.shape
        == stokesI.files._fm._striped_external_array.loader_array.shape
    )
    assert (
        line.files._fm._striped_external_array.loader_array.shape
        != large_visp_dataset.files._fm._striped_external_array.loader_array.shape
    )

    spectrum = stokesI[0]
    assert len(spectrum.files) == 1
    assert spectrum.files._fm.output_shape == stokesI.files._fm.output_shape[1:]
    assert spectrum.files._fm._striped_external_array.loader_array.shape == ()


def test_pickle_sliced_file_manager(file_manager):
    sliced = file_manager[2:5]

    unpickled = pickle.loads(pickle.dumps(sliced))

    assert unpickled.output_shape == sliced.output_shape
    assert_allclose(unpickled._generate_array().compute(), sliced._generate_array().compute())
